"""Copy the local VectorFlow database into the hosted demo's Neon Postgres.

The local docker-compose Postgres (container vectorflow_postgres) must be
running. Its pg_dump/psql do the copy, so nothing needs installing on the
host. Row counts of every table are compared afterwards.

Usage (from the repository root):

    python deploy/seed_neon.py              # refuses if the target already has tables
    python deploy/seed_neon.py --replace    # drops and recreates the copied objects

The target comes from TARGET_DATABASE_URL (environment or the gitignored
deploy/.env.deploy), else DATABASE_URL_UNPOOLED from the repo-root .env.local
written by `neon deploy`. It is handed to the container through the environment,
never on a command line, and never printed.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

CONTAINER = "vectorflow_postgres"
SOURCE_ARGS = ["-U", "vectorflow", "-d", "vectorflow"]
ENV_FILE = Path(__file__).with_name(".env.deploy")
NEON_ENV_FILE = Path(__file__).resolve().parent.parent / ".env.local"

# Neon's role does not own the vector extension; pg_dump's comment on it
# would fail the restore under ON_ERROR_STOP.
DROP_LINES = ("COMMENT ON EXTENSION",)


def read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def load_target() -> str:
    # Explicit TARGET_DATABASE_URL wins (environment, then deploy/.env.deploy).
    # Otherwise use the direct (non-pooled) Neon string that `neon deploy`
    # pulled into the repo-root .env.local: pg_dump/psql restores should not
    # go through PgBouncer.
    url = os.environ.get("TARGET_DATABASE_URL") or read_env_file(ENV_FILE).get("TARGET_DATABASE_URL")
    if not url:
        url = read_env_file(NEON_ENV_FILE).get("DATABASE_URL_UNPOOLED")
    if not url:
        sys.exit(f"No target: set TARGET_DATABASE_URL ({ENV_FILE}) or run `neon deploy` to fill {NEON_ENV_FILE}.")
    return url


def psql(sql: str, *, target: bool, env: dict) -> str:
    """Run one query in the container against the source or the target."""
    cmd = ["docker", "exec"]
    if target:
        cmd += ["-e", "TARGET_DATABASE_URL", CONTAINER, "sh", "-c",
                'psql "$TARGET_DATABASE_URL" -X -tA -v ON_ERROR_STOP=1 -c "$0"', sql]
    else:
        cmd += [CONTAINER, "psql", *SOURCE_ARGS, "-X", "-tA", "-v", "ON_ERROR_STOP=1", "-c", sql]
    res = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if res.returncode != 0:
        sys.exit(f"psql failed ({'target' if target else 'source'}): {res.stderr.strip()}")
    return res.stdout.strip()


def table_counts(*, target: bool, env: dict, tables: list[str]) -> dict[str, int]:
    union = " UNION ALL ".join(f"SELECT '{t}', count(*) FROM public.\"{t}\"" for t in tables)
    out = psql(union, target=target, env=env)
    return {name: int(n) for name, n in (row.split("|") for row in out.splitlines())}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--replace", action="store_true", help="drop and recreate objects in the target first")
    args = parser.parse_args()

    url = load_target()
    env = {**os.environ, "TARGET_DATABASE_URL": url}
    print(f"source: local container {CONTAINER}")
    print(f"target: {urlsplit(url).hostname}")

    tables = psql("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY 1", target=False, env=env).split()
    existing = psql("SELECT count(*) FROM pg_tables WHERE schemaname='public'", target=True, env=env)
    if int(existing) and not args.replace:
        sys.exit(f"Target already has {existing} tables. Re-run with --replace to overwrite them.")

    dump_flags = "--no-owner --no-privileges" + (" --clean --if-exists" if args.replace else "")
    drop = "|".join(DROP_LINES)
    pipeline = (
        f"pg_dump -U vectorflow -d vectorflow {dump_flags} "
        f"| grep -v -E '^({drop})' "
        # One transaction: the live site cannot see (or write into) a
        # half-restored database -- a sign-up during an earlier non-atomic
        # restore took account_id=1 before the sequence was set and broke
        # the primary key build -- and a failure rolls back to the old state.
        f'| psql "$TARGET_DATABASE_URL" -X -q -v ON_ERROR_STOP=1 --single-transaction'
    )
    print(f"copying {len(tables)} tables ...")
    res = subprocess.run(["docker", "exec", "-e", "TARGET_DATABASE_URL", CONTAINER, "bash", "-o", "pipefail", "-c", pipeline],
                         capture_output=True, text=True, env=env)
    if res.returncode != 0:
        sys.exit(f"restore failed: {res.stderr.strip()}")

    src = table_counts(target=False, env=env, tables=tables)
    dst = table_counts(target=True, env=env, tables=tables)
    bad = False
    for t in tables:
        ok = src[t] == dst.get(t)
        bad |= not ok
        print(f"  {'ok ' if ok else 'BAD'} {t:<24} {src[t]:>7} -> {dst.get(t)}")
    if bad:
        sys.exit("Row counts differ; the target is not a faithful copy.")
    print("done: target matches local row counts.")


if __name__ == "__main__":
    main()

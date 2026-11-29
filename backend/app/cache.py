import json
import os
import redis

_client = None

def get_redis():
    global _client
    if _client is None:
        # REDIS_URL (e.g. Upstash's rediss://...) for hosted deploys; local
        # docker-compose Redis otherwise.
        url = os.getenv("REDIS_URL")
        if url:
            _client = redis.Redis.from_url(url, decode_responses=True, socket_timeout=2)
        else:
            _client = redis.Redis(host="localhost", port=6379, decode_responses=True)
    return _client

def cache_key(user_id, top_k):
    return f"rec:{user_id}:{top_k}"

# The cache is an optimisation, not a dependency: if Redis is unreachable,
# a free-tier quota is exhausted, or REDIS_URL is malformed (e.g. Upstash's
# https:// REST URL instead of its rediss:// URL, which raises ValueError),
# recommendations are computed live instead of the endpoint failing.
CACHE_ERRORS = (redis.RedisError, ValueError, OSError)

def get_cached_recommendations(user_id, top_k):
    try:
        raw = get_redis().get(cache_key(user_id, top_k))
    except CACHE_ERRORS as e:
        print(f"[cache] read skipped: {e}", flush=True)
        return None
    return json.loads(raw) if raw else None

def set_cached_recommendations(user_id, top_k, results, ttl_seconds=300):
    try:
        get_redis().set(cache_key(user_id, top_k), json.dumps(results), ex=ttl_seconds)
    except CACHE_ERRORS as e:
        print(f"[cache] write skipped: {e}", flush=True)

def invalidate_user_cache(user_id):
    # Called whenever a user's embedding changes (Phase 4's Kafka consumer) --
    # without this, a user could apply to a job and still see stale
    # recommendations until the TTL expires, which would hide Phase 4's
    # real-time personalization behind a cache.
    try:
        r = get_redis()
        for key in r.scan_iter(match=f"rec:{user_id}:*"):
            r.delete(key)
    except CACHE_ERRORS as e:
        print(f"[cache] invalidate skipped: {e}", flush=True)

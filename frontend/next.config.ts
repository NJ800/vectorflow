import type { NextConfig } from "next";

// STATIC_EXPORT=1 (set by deploy/Dockerfile) builds a plain static site into
// out/, which the FastAPI service serves on the same origin as the API.
// Local `npm run dev` / `npm run build` are unaffected.
const staticExport = process.env.STATIC_EXPORT === "1";

const nextConfig: NextConfig = staticExport
  ? { output: "export", trailingSlash: true }
  : {};

export default nextConfig;

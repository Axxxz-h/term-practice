/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "export",
  images: { unoptimized: true },
  // Static builds are served by FastAPI on the same origin, so API calls use relative URLs.
  // Vitest runs outside Next and keeps its localhost:8000 fallback.
  env: {
    NEXT_PUBLIC_API_BASE_URL: process.env.NEXT_PUBLIC_API_BASE_URL ?? "",
  },
};

export default nextConfig;
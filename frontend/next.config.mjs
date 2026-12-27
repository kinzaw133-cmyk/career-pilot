import path from "path";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

const backendApiUrl = process.env.BACKEND_API_URL?.trim().replace(/\/$/, "");
const isVercelProduction = process.env.VERCEL_ENV === "production";

if (isVercelProduction) {
  if (!backendApiUrl) {
    console.warn(
      "[CareerPilot] BACKEND_API_URL is not set in Vercel production; /api/* proxy rewrites will not be registered."
    );
  } else {
    let parsed;
    try {
      parsed = new URL(backendApiUrl);
    } catch {
      throw new Error(
        `[CareerPilot] Invalid BACKEND_API_URL in Vercel production: "${backendApiUrl}". Expected an HTTPS backend URL.`
      );
    }
    if (
      parsed.hostname === "localhost" ||
      parsed.hostname === "127.0.0.1" ||
      parsed.hostname === "::1"
    ) {
      throw new Error(
        `[CareerPilot] BACKEND_API_URL cannot point to localhost/loopback in Vercel production: "${backendApiUrl}".`
      );
    }
  }
}

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  outputFileTracingRoot: __dirname,
  async rewrites() {
    if (!backendApiUrl) return [];
    return [
      {
        source: "/api/:path*",
        destination: `${backendApiUrl}/api/:path*`,
      },
    ];
  },
};

export default nextConfig;

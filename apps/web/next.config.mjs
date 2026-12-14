import path from "node:path";
import { fileURLToPath } from "node:url";

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  output: "standalone",
  // Корень рабочей области pnpm (там lockfile и общие node_modules). Задан
  // явно, чтобы раскладка standalone-сборки не зависела от догадки Next:
  // сервер всегда в .next/standalone/apps/web/server.js (см. Dockerfile).
  outputFileTracingRoot: path.join(path.dirname(fileURLToPath(import.meta.url)), "../.."),
  experimental: {
    typedRoutes: true,
  },
  // Браузер должен сверять service worker с сервером при каждой проверке,
  // иначе после выкладки телефоны долго живут со старым /sw.js.
  async headers() {
    return [
      {
        source: "/sw.js",
        headers: [{ key: "Cache-Control", value: "no-cache, no-store, must-revalidate" }],
      },
    ];
  },
};

export default nextConfig;

/** @type {import('next').NextConfig} */
const nextConfig = {
  // 'standalone' produces the `node server.js` bundle the Docker image runs. Vercel
  // builds and serves Next its own way and does not want a standalone output, so only
  // emit it when we are NOT on Vercel (Vercel sets VERCEL=1 during the build).
  output: process.env.VERCEL ? undefined : 'standalone',
  eslint: {
    ignoreDuringBuilds: true,
  },
  typescript: {
    ignoreBuildErrors: true,
  },
  async rewrites() {
    return [
      // The public marketing landing page (a self-contained static file with its own
      // bespoke scroll animations) is served at the root. The product app lives under
      // /studio and below. Rewrite keeps the URL as "/" while serving the file.
      // NOTE: rewrites are read at server boot — restart the Next server after changes.
      { source: '/', destination: '/landing.html' },
    ]
  },
}

module.exports = nextConfig

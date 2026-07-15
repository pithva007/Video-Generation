/** @type {import('next').NextConfig} */
const nextConfig = {
  output: 'standalone',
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

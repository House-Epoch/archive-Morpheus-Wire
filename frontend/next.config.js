/** @type {import('next').NextConfig} */
const nextConfig = {
  experimental: {
    serverActions: {
      bodySizeLimit: '2mb',
    },
  },
  // API routes in app/api/cinepro/* handle proxying to backend
};

module.exports = nextConfig;


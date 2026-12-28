const path = require('path')
const { loadEnvConfig } = require('@next/env')

loadEnvConfig(path.join(__dirname))

const backendUrl = (
  process.env.BACKEND_URL ||
  process.env.NEXT_PUBLIC_BACKEND_URL ||
  'http://127.0.0.1:8080'
).replace(/\/$/, '')

/** @type {import('next').NextConfig} */
const nextConfig = {
  turbopack: {
    root: path.join(__dirname),
  },
  async rewrites() {
    return [
      {
        source: '/v1/:path*',
        destination: `${backendUrl}/v1/:path*`,
      },
    ]
  },
}

module.exports = nextConfig

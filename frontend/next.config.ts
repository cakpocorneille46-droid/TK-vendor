import type { NextConfig } from 'next';

const nextConfig: NextConfig = {
  poweredByHeader: false,
  // La photo est envoyée via une Server Action : on dépasse la limite par défaut (1 Mo).
  experimental: { serverActions: { bodySizeLimit: '6mb' } },
};

export default nextConfig;

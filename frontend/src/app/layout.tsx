import type { Metadata, Viewport } from 'next';
import '@fontsource-variable/dm-sans';
import '@fontsource-variable/fraunces';
import './globals.css';

export const metadata: Metadata = {
  title: { default: 'Portail exploitant WiFi', template: '%s · Ticket+' },
  description: 'Créez votre compte opérateur Ticket+ et préparez votre activité de hotspot WiFi au Bénin.',
  icons: { icon: '/favicon.svg' },
};

export const viewport: Viewport = { width: 'device-width', initialScale: 1 };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="fr">
      <body>{children}</body>
    </html>
  );
}

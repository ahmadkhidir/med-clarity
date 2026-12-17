import type { Metadata, Viewport } from 'next';
import { Noto_Sans, Noto_Sans_Display } from 'next/font/google';
import '@/theme/globals.css';
import { AppHeader } from '@/components/AppHeader';
import { PreferencesProvider } from '@/components/preferences/PreferencesProvider';
import { colorPalette } from '@/theme/tokens';

const notoSans = Noto_Sans({
  subsets: ['latin', 'latin-ext'],
  weight: ['400', '500'],
  variable: '--font-noto-sans',
  display: 'swap',
});

const notoSansDisplay = Noto_Sans_Display({
  subsets: ['latin', 'latin-ext'],
  weight: ['600', '700'],
  variable: '--font-noto-sans-display',
  display: 'swap',
});

export const metadata: Metadata = {
  title: {
    default: 'MedClarity',
    template: '%s · MedClarity',
  },
  description: 'Know what your doctor said.',
  applicationName: 'MedClarity',
  icons: {
    icon: [
      { url: '/brand-mark/favicon.ico', sizes: '16x16 32x32', type: 'image/x-icon' },
      { url: '/brand-mark/icon-192.png', sizes: '192x192', type: 'image/png' },
      { url: '/brand-mark/icon-512.png', sizes: '512x512', type: 'image/png' },
      { url: '/brand-mark/master.svg', sizes: 'any', type: 'image/svg+xml' },
    ],
    apple: [{ url: '/brand-mark/icon-180.png', sizes: '180x180', type: 'image/png' }],
  },
};

export const viewport: Viewport = {
  width: 'device-width',
  initialScale: 1,
  themeColor: [
    { media: '(prefers-color-scheme: light)', color: colorPalette.primary[700].light },
    { media: '(prefers-color-scheme: dark)', color: colorPalette.primary[700].dark },
  ],
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en-NG" dir="ltr" className={`${notoSans.variable} ${notoSansDisplay.variable}`}>
      <body>
        <a
          href="#main-content"
          className="sr-only focus:not-sr-only focus:mt-space-3 focus:inline-block focus:self-center focus:rounded-md focus:bg-primary-700 focus:px-space-4 focus:py-space-2 focus:text-label focus:text-primary-100"
        >
          Skip to main content
        </a>
        <PreferencesProvider>
          <AppHeader />
          {children}
        </PreferencesProvider>
      </body>
    </html>
  );
}

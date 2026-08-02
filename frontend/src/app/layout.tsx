import type { Metadata } from 'next';
import '@fontsource-variable/inter';
import '@fontsource/noto-sans-sc/400.css';
import '@fontsource/noto-sans-sc/500.css';
import '@fontsource/noto-sans-sc/600.css';
import '@fontsource/noto-serif-sc/600.css';
import '@fontsource/noto-serif-sc/700.css';
import './globals.css';
import { AppProviders } from '@/components/AppProviders';
import { Footer } from '@/components/Footer';
import { Header } from '@/components/Header';

export const metadata: Metadata = {
  title: { default: 'LIS 文献前沿', template: '%s | LIS 文献前沿' },
  description: '面向图书情报学研究的开放元数据追踪与双语检索站。',
  metadataBase: new URL('https://lis.624work.club'),
  robots: { index: false, follow: false },
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="zh-CN" suppressHydrationWarning>
      <body>
        <AppProviders>
          <a href="#main-content" className="skip-link">跳到主要内容</a>
          <Header />
          {children}
          <Footer />
        </AppProviders>
      </body>
    </html>
  );
}

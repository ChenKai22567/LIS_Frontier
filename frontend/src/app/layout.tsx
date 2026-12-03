import type { Metadata } from 'next';
import '@fontsource-variable/inter';
import '@fontsource/noto-sans-sc/400.css';
import '@fontsource/noto-sans-sc/500.css';
import '@fontsource/noto-sans-sc/600.css';
import '@fontsource/noto-serif-sc/600.css';
import '@fontsource/noto-serif-sc/700.css';
import './globals.css';
import { ReaderProvider } from '@/components/ReaderProvider';
import { AppProviders } from '@/components/AppProviders';
import { Footer } from '@/components/Footer';
import { Header } from '@/components/Header';

/**
 * 全站元数据集中放在根布局中，避免静态导出的各页面重复声明站点身份。
 * robots 主动关闭索引，因为 v1 是团队文献工具，公开 URL 不等同于希望搜索引擎收录。
 */
export const metadata: Metadata = {
  title: { default: 'LIS 文献前沿', template: '%s | LIS 文献前沿' },
  description: '面向图书情报学研究的开放元数据追踪与双语检索站。',
  metadataBase: new URL('https://lis.624work.club'),
  robots: { index: false, follow: false },
};

/**
 * 根布局只负责跨页面不变的外壳：上下文、无障碍跳转、导航和页脚。
 * `suppressHydrationWarning` 用于容纳客户端恢复的明暗主题属性，避免本地偏好与服务端默认值不同时报出误导性的 hydration 警告。
 */
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="zh-CN" suppressHydrationWarning>
      <body>
        <AppProviders><ReaderProvider>
          <a href="#main-content" className="skip-link">跳到主要内容</a>
          <Header />
          {children}
          <Footer />
        </ReaderProvider></AppProviders>
      </body>
    </html>
  );
}

import type { Metadata } from 'next';
import { Suspense } from 'react';
import { PaperDetailView } from '@/components/PaperDetailView';

/** 详情页标题由静态外壳提供，具体文献信息在客户端按 `?id=` 获取。 */
export const metadata: Metadata = { title: '文献详情' };

/** Suspense 是 useSearchParams 在 Next.js 静态导出模式下正常工作的必要边界。 */
export default function PaperPage() {
  return <Suspense><PaperDetailView /></Suspense>;
}

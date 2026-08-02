import type { Metadata } from 'next';
import { Suspense } from 'react';
import { PaperDetailView } from '@/components/PaperDetailView';

export const metadata: Metadata = { title: '文献详情' };

export default function PaperPage() {
  return <Suspense><PaperDetailView /></Suspense>;
}

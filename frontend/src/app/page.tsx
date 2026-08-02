import { Suspense } from 'react';
import { LiteratureExplorer } from '@/components/LiteratureExplorer';

export default function HomePage() {
  return <Suspense><LiteratureExplorer /></Suspense>;
}

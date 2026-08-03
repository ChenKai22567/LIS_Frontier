import { Suspense } from 'react';
import { LiteratureExplorer } from '@/components/LiteratureExplorer';

/**
 * 首页组件读取 URL 查询参数，因此用 Suspense 建立静态导出所需的客户端边界；
 * 数据加载与交互状态全部留在 LiteratureExplorer，页面入口保持无状态。
 */
export default function HomePage() {
  return <Suspense><LiteratureExplorer /></Suspense>;
}

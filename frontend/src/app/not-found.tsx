import Link from 'next/link';

/** 静态导出环境没有服务端重定向能力，因此为未知路径提供可直接返回文献库的轻量兜底页。 */
export default function NotFound() {
  return <main id="main-content" className="mx-auto max-w-3xl px-4 py-24 text-center"><p className="font-mono text-sm text-accent">404</p><h1 className="mt-3 font-serif text-4xl font-semibold text-primary">页面不存在</h1><p className="mt-4 text-neutral-500">返回文献库继续检索。</p><Link href="/" className="action-button mt-7">返回文献库</Link></main>;
}

'use client';

import { useApp } from '@/components/AppProviders';

/** 页脚复用全局字典，并在运行时计算年份，避免每年为纯展示信息重新发版。 */
export function Footer() {
  const { t } = useApp();
  return (
    <footer className="mt-20 border-t border-neutral-200/70 bg-neutral-50/70 dark:border-neutral-700/60 dark:bg-neutral-900/40">
      <div className="mx-auto flex max-w-6xl flex-col gap-2 px-4 py-6 text-xs text-neutral-500 sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:px-8">
        <p>{t.copyright}</p>
        <p>© {new Date().getFullYear()} {t.brand} · <a className="hover:text-accent" href="https://624work.club/">624work.club</a></p>
      </div>
    </footer>
  );
}

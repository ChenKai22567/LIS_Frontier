'use client';

import { useState } from 'react';
import Link from 'next/link';
import { AnimatePresence, motion } from 'framer-motion';
import {
  Bars3Icon,
  ComputerDesktopIcon,
  MoonIcon,
  SunIcon,
  XMarkIcon,
} from '@heroicons/react/24/outline';
import { useApp } from '@/components/AppProviders';
import { AccountButton } from '@/components/ReaderProvider';
import { LanguageToggle } from '@/components/LanguageToggle';

/**
 * 顶栏在桌面端直接展示主导航，在窄屏上折叠为菜单，以保持品牌与常用显示设置始终可达。
 * 外部博客使用普通 `<a>`，站内路由则使用 Next Link，避免给外链施加客户端路由语义。
 */
export function Header() {
  const { theme, toggleTheme, t } = useApp();
  const [open, setOpen] = useState(false);
  // 文案每次随 locale 字典重建，确保切换语言后移动端和桌面端同时更新。
  const nav = [
    { href: '/', label: t.library },
    { href: '/#status', label: t.status },
    { href: 'https://624work.club/', label: t.blog, external: true },
  ];

  return (
    <header className="sticky top-0 z-40 border-b border-transparent bg-background/88 backdrop-blur-xl supports-[backdrop-filter]:bg-background/78">
      <nav aria-label="Main navigation" className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6 lg:h-20 lg:px-8">
        <Link href="/" className="min-w-0 truncate font-serif text-base min-[420px]:text-xl font-semibold tracking-tight text-primary transition-colors hover:text-accent lg:text-2xl">
          {t.brand}
        </Link>
        <div className="hidden items-center gap-1 lg:flex">
          {nav.map((item) => (
            item.external ? (
              <a key={item.href} href={item.href} target="_blank" rel="noreferrer" className="nav-link">{item.label}</a>
            ) : (
              <Link key={item.href} href={item.href} className="nav-link">{item.label}</Link>
            )
          ))}
          <div className="ml-2"><LanguageToggle /></div>
          <button type="button" onClick={toggleTheme} className="icon-button" title={t.toggleTheme} aria-label={t.toggleTheme}>
            {theme === 'dark' ? <MoonIcon className="h-4 w-4" /> : <SunIcon className="h-4 w-4" />}
          </button>
          <AccountButton />
        </div>
        <div className="flex items-center gap-1 sm:gap-2 lg:hidden">
          <LanguageToggle />
          <button type="button" onClick={toggleTheme} className="icon-button" aria-label={t.toggleTheme}>
            {theme === 'dark' ? <MoonIcon className="h-4 w-4" /> : <ComputerDesktopIcon className="h-4 w-4" />}
          </button>
          <AccountButton />
          <button type="button" onClick={() => setOpen((value) => !value)} className="icon-button" aria-label={t.openMenu} aria-expanded={open}>
            {open ? <XMarkIcon className="h-5 w-5" /> : <Bars3Icon className="h-5 w-5" />}
          </button>
        </div>
      </nav>
      <AnimatePresence>
        {/* 高度动画只包裹移动菜单本身，顶栏继续 sticky，展开时不会导致导航按钮失去位置参照。 */}
        {open && (
          <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} className="overflow-hidden border-t border-neutral-200 bg-background lg:hidden">
            <div className="mx-auto grid max-w-7xl gap-1 px-4 py-3 sm:px-6 lg:px-8">
              {nav.map((item) => item.external ? (
                <a key={item.href} href={item.href} target="_blank" rel="noreferrer" className="mobile-nav-link">{item.label}</a>
              ) : (
                <Link key={item.href} href={item.href} onClick={() => setOpen(false)} className="mobile-nav-link">{item.label}</Link>
              ))}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </header>
  );
}

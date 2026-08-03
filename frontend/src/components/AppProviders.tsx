'use client';

import { createContext, useContext, useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { messages, type Locale } from '@/lib/i18n';

type Theme = 'light' | 'dark';

/**
 * 仅暴露真正需要跨页面共享的显示偏好与翻译字典，避免把业务数据塞入全局上下文，
 * 从而让检索请求仍可按页面独立取消和重试。
 */
interface AppContextValue {
  locale: Locale;
  setLocale: (locale: Locale) => void;
  theme: Theme;
  toggleTheme: () => void;
  t: (typeof messages)[Locale];
}

const AppContext = createContext<AppContextValue | null>(null);

/** 为整站统一恢复语言/主题偏好，并同步 `<html>` 属性供 CSS 与辅助技术读取。 */
export function AppProviders({ children }: { children: ReactNode }) {
  // 首次渲染固定使用中文和亮色，保证服务端 HTML 可预测；挂载后再恢复浏览器偏好。
  const [locale, setLocaleState] = useState<Locale>('zh');
  const [theme, setTheme] = useState<Theme>('light');

  useEffect(() => {
    // localStorage 的值属于不可信输入，必须收窄到受支持的联合类型后才能写入状态。
    const savedLocale = window.localStorage.getItem('lis-locale');
    const savedTheme = window.localStorage.getItem('lis-theme');
    if (savedLocale === 'zh' || savedLocale === 'en') setLocaleState(savedLocale);
    if (savedTheme === 'light' || savedTheme === 'dark') setTheme(savedTheme);
    else if (window.matchMedia('(prefers-color-scheme: dark)').matches) setTheme('dark');
  }, []);

  useEffect(() => {
    // 同时维护 class 与 data-theme：前者服务 Tailwind dark 变体，后者服务自定义 CSS 变量。
    document.documentElement.classList.toggle('dark', theme === 'dark');
    document.documentElement.dataset.theme = theme;
    window.localStorage.setItem('lis-theme', theme);
  }, [theme]);

  useEffect(() => {
    // 更新文档语言可让屏幕阅读器切换发音规则，而不只是替换页面可见文本。
    document.documentElement.lang = locale === 'zh' ? 'zh-CN' : 'en';
    window.localStorage.setItem('lis-locale', locale);
  }, [locale]);

  // useMemo 稳定 Context 引用，避免与语言、主题无关的父组件刷新导致整棵子树重渲染。
  const value = useMemo<AppContextValue>(() => ({
    locale,
    setLocale: setLocaleState,
    theme,
    toggleTheme: () => setTheme((current) => current === 'light' ? 'dark' : 'light'),
    t: messages[locale],
  }), [locale, theme]);

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

/** 强制调用方位于 Provider 内，尽早暴露布局接线错误，而不是稍后出现空值异常。 */
export function useApp(): AppContextValue {
  const value = useContext(AppContext);
  if (!value) throw new Error('useApp must be used inside AppProviders');
  return value;
}

'use client';

import { useEffect, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { ChevronDownIcon, LanguageIcon } from '@heroicons/react/24/outline';
import { useApp } from '@/components/AppProviders';

const labels = { zh: '中文', en: 'English' } as const;

export function LanguageToggle() {
  const { locale, setLocale } = useApp();
  const [mounted, setMounted] = useState(false);
  const [isOpen, setIsOpen] = useState(false);

  useEffect(() => setMounted(true), []);

  if (!mounted) {
    return (
      <div className="flex h-10 w-14 items-center justify-center rounded-lg border border-neutral-200 bg-background dark:border-[rgba(148,163,184,0.24)] dark:bg-neutral-800">
        <div className="h-4 w-6 animate-pulse rounded bg-neutral-300" />
      </div>
    );
  }

  const currentLabel = labels[locale];
  return (
    <div className="relative">
      <motion.button
        whileHover={{ scale: 1.05 }}
        whileTap={{ scale: 0.95 }}
        type="button"
        onMouseDown={(event) => event.preventDefault()}
        onClick={() => setIsOpen((value) => !value)}
        className="flex h-10 items-center justify-center gap-1 rounded-lg border border-neutral-200 bg-background px-2 text-neutral-600 transition-all duration-200 hover:bg-neutral-50 hover:text-primary focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/50 dark:border-[rgba(148,163,184,0.24)] dark:bg-neutral-800 dark:text-neutral-400 dark:hover:bg-neutral-700 dark:hover:text-white"
        title={currentLabel}
        aria-label={currentLabel}
        aria-expanded={isOpen}
      >
        <LanguageIcon className="h-4 w-4" />
        <span className="text-xs font-medium">{currentLabel}</span>
        <ChevronDownIcon className="h-3.5 w-3.5" />
      </motion.button>

      <AnimatePresence>
        {isOpen && (
          <motion.div
            initial={{ opacity: 0, scale: 0.95, y: -10 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.95, y: -10 }}
            className="absolute right-0 z-50 mt-2 w-36 rounded-lg border border-neutral-200 bg-background shadow-lg dark:border-[rgba(148,163,184,0.24)] dark:bg-neutral-800"
          >
            <div className="py-1">
              {(['zh', 'en'] as const).map((option) => (
                <button
                  key={option}
                  type="button"
                  onClick={() => {
                    setLocale(option);
                    setIsOpen(false);
                  }}
                  className={`flex w-full items-center justify-between px-3 py-2 text-sm transition-colors duration-200 hover:bg-neutral-50 dark:hover:bg-neutral-700 ${locale === option ? 'bg-accent/10 text-accent' : 'text-neutral-700 dark:text-neutral-300'}`}
                >
                  <span>{labels[option]}</span>
                  <span className="text-xs opacity-70">{option.toUpperCase()}</span>
                </button>
              ))}
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {isOpen && <div className="fixed inset-0 z-40" onClick={() => setIsOpen(false)} />}
    </div>
  );
}

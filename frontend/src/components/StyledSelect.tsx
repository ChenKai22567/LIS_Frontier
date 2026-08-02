'use client';

import { useId, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { CheckIcon, ChevronDownIcon } from '@heroicons/react/24/outline';

export interface StyledSelectOption {
  value: string;
  label: string;
  meta?: string;
}

interface Props {
  value: string;
  options: StyledSelectOption[];
  onChange: (value: string) => void;
  ariaLabel: string;
  wrapperClassName?: string;
}

export function StyledSelect({ value, options, onChange, ariaLabel, wrapperClassName = '' }: Props) {
  const [open, setOpen] = useState(false);
  const menuId = useId();
  const selected = options.find((option) => option.value === value) || options[0];

  return (
    <div className={`relative mt-1.5 ${wrapperClassName}`}>
      <motion.button
        whileTap={{ scale: 0.99 }}
        type="button"
        onClick={() => setOpen((current) => !current)}
        className="flex min-h-10 w-full items-center justify-between gap-3 rounded-lg border border-neutral-200 bg-background px-3 py-2 text-left text-sm text-neutral-700 transition-all duration-200 hover:border-accent hover:bg-neutral-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/50 dark:border-[rgba(148,163,184,0.24)] dark:bg-neutral-800 dark:text-neutral-300 dark:hover:bg-neutral-700"
        aria-label={ariaLabel}
        aria-expanded={open}
        aria-controls={menuId}
      >
        <span className="min-w-0 flex-1 truncate">{selected?.label}</span>
        <ChevronDownIcon className={`h-3.5 w-3.5 shrink-0 transition-transform duration-200 ${open ? 'rotate-180' : ''}`} />
      </motion.button>

      <AnimatePresence>
        {open && (
          <motion.div
            id={menuId}
            initial={{ opacity: 0, scale: 0.95, y: -10 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.95, y: -10 }}
            className="absolute left-0 right-0 z-50 mt-2 max-h-72 min-w-full overflow-y-auto rounded-lg border border-neutral-200 bg-background shadow-lg dark:border-[rgba(148,163,184,0.24)] dark:bg-neutral-800"
            role="listbox"
          >
            <div className="py-1">
              {options.map((option) => {
                const isSelected = option.value === value;
                return (
                  <button
                    key={option.value || '__all'}
                    type="button"
                    onClick={() => {
                      onChange(option.value);
                      setOpen(false);
                    }}
                    className={`flex w-full items-center justify-between gap-3 px-3 py-2 text-left text-sm transition-colors duration-200 hover:bg-neutral-50 dark:hover:bg-neutral-700 ${isSelected ? 'bg-accent/10 text-accent' : 'text-neutral-700 dark:text-neutral-300'}`}
                    role="option"
                    aria-selected={isSelected}
                  >
                    <span className="min-w-0 flex-1 break-words">{option.label}</span>
                    {option.meta ? <span className="shrink-0 text-xs tabular-nums opacity-70">{option.meta}</span> : null}
                    {isSelected ? <CheckIcon className="h-3.5 w-3.5 shrink-0" /> : null}
                  </button>
                );
              })}
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {open && <button type="button" className="fixed inset-0 z-40 cursor-default" aria-label="Close menu" onClick={() => setOpen(false)} />}
    </div>
  );
}

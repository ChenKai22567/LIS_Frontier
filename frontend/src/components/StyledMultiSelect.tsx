'use client';

import { useId, useMemo, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { CheckIcon, ChevronDownIcon, MagnifyingGlassIcon, MinusIcon } from '@heroicons/react/24/outline';

/** 多选项可附带数量与分组说明，主标签仍保持简洁，详细信息只在展开菜单中出现。 */
export interface StyledMultiSelectOption {
  value: string;
  label: string;
  meta?: string;
  description?: string;
}

/** 组件只维护 UI 状态，最终选中值由调用方持有，便于同步进统一查询参数。 */
interface Props {
  values: string[];
  /**
   * 由其他筛选条件推导出的关联值：菜单以减号表示，但不属于主动筛选值。
   * 用户点击关联值后，它会进入 values 并转为普通对勾；再次取消则退回减号。
   */
  indeterminateValues?: string[];
  options: StyledMultiSelectOption[];
  onChange: (values: string[]) => void;
  ariaLabel: string;
  allLabel: string;
  selectedLabel: (count: number) => string;
  doneLabel: string;
  searchable?: boolean;
  searchPlaceholder?: string;
  emptyLabel?: string;
  wrapperClassName?: string;
}

/**
 * 支持 facet 搜索、计数和“全部”语义的受控多选下拉。
 * 不在关闭时清空搜索词，用户暂时收起再展开仍能继续筛选长列表。
 */
export function StyledMultiSelect({
  values,
  indeterminateValues = [],
  options,
  onChange,
  ariaLabel,
  allLabel,
  selectedLabel,
  doneLabel,
  searchable = false,
  searchPlaceholder = '',
  emptyLabel = '',
  wrapperClassName = '',
}: Props) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState('');
  const menuId = useId();
  // 主动值优先于半选值，确保用户显式勾选一个关联项后只显示对勾，不重复计数。
  const passiveValues = indeterminateValues.filter((value) => !values.includes(value));
  const displayedValues = [...new Set([...values, ...passiveValues])];
  // 只从当前 options 解析标签；值暂不在候选集中时仍由数字摘要保留其存在感。
  const selected = options.filter((option) => displayedValues.includes(option.value));
  const filtered = useMemo(() => {
    // 标签和期刊池说明同时参与搜索，便于按期刊名或所属主题池定位选项。
    const needle = search.trim().toLocaleLowerCase();
    if (!needle) return options;
    return options.filter((option) => `${option.label} ${option.description || ''}`.toLocaleLowerCase().includes(needle));
  }, [options, search]);
  // 一至两个选项直接显示名称，更多选项改为计数，避免按钮宽度随选择无限增长。
  const summary = displayedValues.length === 0
    ? allLabel
    : selected.length === 1
      ? selected[0].label
      : selected.length === 2
        ? selected.map((option) => option.label).join(' · ')
        : selectedLabel(displayedValues.length);

  // 保持选择顺序稳定，既让 URL 可预测，也避免每次切换造成菜单条目视觉重排。
  const toggle = (value: string) => {
    onChange(values.includes(value) ? values.filter((item) => item !== value) : [...values, value]);
  };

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
        <span className="min-w-0 flex-1 truncate">{summary}</span>
        {displayedValues.length > 0 && <span className="tabular shrink-0 rounded bg-accent/10 px-1.5 py-0.5 text-[10px] font-semibold text-accent">{displayedValues.length}</span>}
        <ChevronDownIcon className={`h-3.5 w-3.5 shrink-0 transition-transform duration-200 ${open ? 'rotate-180' : ''}`} />
      </motion.button>

      <AnimatePresence>
        {/* 菜单声明 aria-multiselectable，使多个 aria-selected=true 不会被读屏器误判为异常。 */}
        {open && (
          <motion.div
            id={menuId}
            initial={{ opacity: 0, scale: 0.97, y: -8 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.97, y: -8 }}
            className="absolute left-0 right-0 z-50 mt-2 min-w-full overflow-hidden rounded-lg border border-neutral-200 bg-background shadow-lg dark:border-[rgba(148,163,184,0.24)] dark:bg-neutral-800"
            role="listbox"
            aria-multiselectable="true"
          >
            {searchable && (
              <div className="border-b border-neutral-200 p-2 dark:border-[rgba(148,163,184,0.18)]">
                <label className="relative block">
                  <MagnifyingGlassIcon className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-neutral-400" />
                  <input
                    type="search"
                    value={search}
                    onChange={(event) => setSearch(event.target.value)}
                    placeholder={searchPlaceholder}
                    className="min-h-9 w-full rounded-md border border-neutral-200 bg-neutral-50 py-1.5 pl-8 pr-3 text-xs text-neutral-700 outline-none transition-colors placeholder:text-neutral-400 focus:border-accent dark:border-[rgba(148,163,184,0.2)] dark:bg-neutral-900 dark:text-neutral-200"
                  />
                </label>
              </div>
            )}
            <div className="max-h-64 overflow-y-auto py-1">
              {/* 空数组是 API 约定的“全部”，而不是一个需要与其他值组合的虚拟选项。 */}
              <button
                type="button"
                onClick={() => onChange([])}
                className={`flex w-full items-center gap-3 px-3 py-2 text-left text-sm transition-colors duration-200 hover:bg-neutral-50 dark:hover:bg-neutral-700 ${displayedValues.length === 0 ? 'bg-accent/10 text-accent' : 'text-neutral-700 dark:text-neutral-300'}`}
                role="option"
                aria-selected={displayedValues.length === 0}
              >
                <span className={`flex h-4 w-4 shrink-0 items-center justify-center rounded border ${displayedValues.length === 0 ? 'border-accent bg-accent text-white' : 'border-neutral-300 dark:border-neutral-600'}`}>
                  {displayedValues.length === 0 && <CheckIcon className="h-3 w-3" />}
                </span>
                <span className="min-w-0 flex-1">{allLabel}</span>
              </button>
              {filtered.map((option) => {
                const isSelected = values.includes(option.value);
                const isIndeterminate = !isSelected && passiveValues.includes(option.value);
                const isMarked = isSelected || isIndeterminate;
                return (
                  <button
                    key={option.value}
                    type="button"
                    onClick={() => toggle(option.value)}
                    className={`flex w-full items-center gap-3 px-3 py-2 text-left text-sm transition-colors duration-200 hover:bg-neutral-50 dark:hover:bg-neutral-700 ${isMarked ? 'bg-accent/10 text-accent' : 'text-neutral-700 dark:text-neutral-300'}`}
                    role="option"
                    aria-selected={isMarked}
                  >
                    <span className={`flex h-4 w-4 shrink-0 items-center justify-center rounded border ${isSelected ? 'border-accent bg-accent text-white' : isIndeterminate ? 'border-accent bg-accent/10 text-accent' : 'border-neutral-300 dark:border-neutral-600'}`}>
                      {isSelected ? <CheckIcon className="h-3 w-3" /> : isIndeterminate ? <MinusIcon className="h-3 w-3" /> : null}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block break-words">{option.label}</span>
                      {option.description && <span className="mt-0.5 block text-[11px] text-neutral-400">{option.description}</span>}
                    </span>
                    {option.meta && <span className="tabular shrink-0 text-xs opacity-70">{option.meta}</span>}
                  </button>
                );
              })}
              {filtered.length === 0 && <p className="px-3 py-5 text-center text-xs text-neutral-400">{emptyLabel}</p>}
            </div>
            <div className="flex items-center justify-between border-t border-neutral-200 px-3 py-2 dark:border-[rgba(148,163,184,0.18)]">
              <span className="tabular text-[11px] text-neutral-400">{displayedValues.length ? selectedLabel(displayedValues.length) : allLabel}</span>
              <button type="button" onClick={() => setOpen(false)} className="text-xs font-semibold text-accent transition-opacity hover:opacity-70">{doneLabel}</button>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* 透明点击层覆盖菜单外区域；菜单 z-50 高于此层的 z-40，内部操作不受影响。 */}
      {open && <button type="button" className="fixed inset-0 z-40 cursor-default" aria-label="Close menu" onClick={() => setOpen(false)} />}
    </div>
  );
}

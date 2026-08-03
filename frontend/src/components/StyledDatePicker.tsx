'use client';

import { useId, useMemo, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { CalendarDaysIcon, ChevronDownIcon, ChevronLeftIcon, ChevronRightIcon } from '@heroicons/react/24/outline';
import { useApp } from '@/components/AppProviders';
import { isoLocal } from '@/lib/dateRanges';

/** 日期值统一采用无时区的 YYYY-MM-DD；min/max 与可用年份分别控制合法范围和数据提示。 */
interface Props {
  value: string;
  onChange: (value: string) => void;
  ariaLabel: string;
  placeholder: string;
  min?: string;
  max?: string;
  align?: 'left' | 'right';
  availableYears?: number[];
}

/**
 * 只接受严格 ISO 日期，避免 `new Date(string)` 在不同浏览器把无时区日期解释成 UTC 或本地时间。
 * 用数字构造函数明确得到本地午夜，与快捷日期筛选保持一致。
 */
function parseIso(value: string): Date | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (!match) return null;
  return new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
}

/** 月历状态固定在每月 1 日，翻月时不会受 29/30/31 日溢出影响。 */
function monthStart(value: Date): Date {
  return new Date(value.getFullYear(), value.getMonth(), 1);
}

/**
 * 自定义日期选择器同时提供月历与十年年份面板；灰色年份表示当前数据 facet 中没有记录，
 * 但只要未超出 min/max 仍允许选择，以区分“没有信息”与“日期不合法”。
 */
export function StyledDatePicker({ value, onChange, ariaLabel, placeholder, min = '', max = '', align = 'left', availableYears = [] }: Props) {
  const { locale, t } = useApp();
  const today = useMemo(() => new Date(), []);
  const todayIso = isoLocal(today);
  const [open, setOpen] = useState(false);
  const [month, setMonth] = useState(() => monthStart(parseIso(value) || today));
  const [yearMode, setYearMode] = useState(false);
  const [decadeStart, setDecadeStart] = useState(() => Math.floor((parseIso(value) || today).getFullYear() / 10) * 10);
  const menuId = useId();
  const selectedDate = parseIso(value);
  const formatterLocale = locale === 'zh' ? 'zh-CN' : 'en-US';
  // 桌面端使用本地化易读日期，窄屏改用紧凑数字格式，防止两列日期框文本被截断。
  const displayValue = selectedDate
    ? new Intl.DateTimeFormat(formatterLocale, { year: 'numeric', month: 'short', day: 'numeric' }).format(selectedDate)
    : placeholder;
  const compactValue = value ? value.replaceAll('-', '/') : placeholder;
  const monthLabel = new Intl.DateTimeFormat(formatterLocale, { year: 'numeric', month: 'long' }).format(month);
  const availableYearSet = useMemo(() => new Set(availableYears), [availableYears]);
  const minYear = parseIso(min)?.getFullYear();
  const maxYear = parseIso(max)?.getFullYear();
  // 选取一个已知周一作为起点，生成“周一到周日”的本地化窄字符表头。
  const weekdayLabels = useMemo(
    () => Array.from({ length: 7 }, (_, index) => new Intl.DateTimeFormat(formatterLocale, { weekday: 'narrow' }).format(new Date(2026, 0, 5 + index))),
    [formatterLocale],
  );
  const days = useMemo(() => {
    // 将原生周日=0 转为周一=0，与中文及学术日历的常用周序一致。
    const offset = (new Date(month.getFullYear(), month.getMonth(), 1).getDay() + 6) % 7;
    const count = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
    const cells = Math.ceil((offset + count) / 7) * 7;
    // 空单元格补齐整周，保证月份切换时表格列位置稳定。
    return Array.from({ length: cells }, (_, index) => {
      const day = index - offset + 1;
      return day > 0 && day <= count ? day : null;
    });
  }, [month]);

  // 日期一经选中立即提交并关闭，减少移动端额外的“确认”步骤。
  const choose = (day: number) => {
    onChange(isoLocal(new Date(month.getFullYear(), month.getMonth(), day)));
    setOpen(false);
  };
  // ISO 日期按字典序即可比较年月日，省去再次解析并规避时区偏移。
  const outsideRange = (candidate: string) => Boolean((min && candidate < min) || (max && candidate > max));

  return (
    <div className="relative mt-1.5">
      <motion.button
        whileTap={{ scale: 0.99 }}
        type="button"
        onClick={() => {
          // 每次重新打开都以当前已选日期为中心，避免用户上次浏览的远端月份造成困惑。
          if (!open) {
            const target = monthStart(parseIso(value) || today);
            setMonth(target);
            setDecadeStart(Math.floor(target.getFullYear() / 10) * 10);
            setYearMode(false);
          }
          setOpen((current) => !current);
        }}
        className="flex min-h-10 w-full items-center justify-between gap-2 rounded-lg border border-neutral-200 bg-background px-3 py-2 text-left text-sm text-neutral-700 transition-all duration-200 hover:border-accent hover:bg-neutral-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/50 dark:border-[rgba(148,163,184,0.24)] dark:bg-neutral-800 dark:text-neutral-300 dark:hover:bg-neutral-700"
        aria-label={ariaLabel}
        aria-expanded={open}
        aria-controls={menuId}
      >
        <CalendarDaysIcon className="h-4 w-4 shrink-0 text-neutral-400" />
        <span className={`min-w-0 flex-1 truncate ${value ? '' : 'text-neutral-400'}`}>
          <span className="sm:hidden">{compactValue}</span>
          <span className="hidden sm:inline">{displayValue}</span>
        </span>
        <ChevronDownIcon className={`h-3.5 w-3.5 shrink-0 transition-transform duration-200 ${open ? 'rotate-180' : ''}`} />
      </motion.button>

      <AnimatePresence>
        {open && (
          <motion.div
            id={menuId}
            initial={{ opacity: 0, scale: 0.97, y: -8 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.97, y: -8 }}
            className={`absolute z-50 mt-2 w-72 max-w-[calc(100vw-2rem)] rounded-lg border border-neutral-200 bg-background p-3 shadow-lg dark:border-[rgba(148,163,184,0.24)] dark:bg-neutral-800 ${align === 'right' ? 'right-0' : 'left-0'}`}
            role="dialog"
            aria-label={ariaLabel}
          >
            <div className="flex items-center justify-between">
              <button type="button" onClick={() => yearMode ? setDecadeStart((current) => current - 10) : setMonth((current) => new Date(current.getFullYear(), current.getMonth() - 1, 1))} className="flex h-8 w-8 items-center justify-center rounded-md text-neutral-500 transition-colors hover:bg-neutral-100 hover:text-accent dark:hover:bg-neutral-700" aria-label={yearMode ? t.previousYears : t.previousMonth}>
                <ChevronLeftIcon className="h-4 w-4" />
              </button>
              <button type="button" onClick={() => setYearMode((current) => !current)} className="rounded-md px-3 py-1.5 text-sm font-semibold text-primary transition-colors hover:bg-neutral-100 hover:text-accent dark:hover:bg-neutral-700" aria-label={`${t.chooseYear}: ${month.getFullYear()}`} aria-expanded={yearMode}>
                {yearMode ? `${decadeStart}–${decadeStart + 9}` : monthLabel}
              </button>
              <button type="button" onClick={() => yearMode ? setDecadeStart((current) => current + 10) : setMonth((current) => new Date(current.getFullYear(), current.getMonth() + 1, 1))} className="flex h-8 w-8 items-center justify-center rounded-md text-neutral-500 transition-colors hover:bg-neutral-100 hover:text-accent dark:hover:bg-neutral-700" aria-label={yearMode ? t.nextYears : t.nextMonth}>
                <ChevronRightIcon className="h-4 w-4" />
              </button>
            </div>
            {yearMode ? (
              <div className="mt-3 grid grid-cols-5 gap-2 py-2">
                {Array.from({ length: 10 }, (_, index) => decadeStart + index).map((year) => {
                  const selected = year === month.getFullYear();
                  // hasData 只影响颜色，不禁用年份；用户仍可构造尚无结果的合法日期筛选。
                  const hasData = availableYearSet.has(year);
                  const disabled = Boolean((minYear && year < minYear) || (maxYear && year > maxYear));
                  return (
                    <button
                      key={year}
                      type="button"
                      disabled={disabled}
                      onClick={() => {
                        setMonth((current) => new Date(year, current.getMonth(), 1));
                        setYearMode(false);
                      }}
                      className={`rounded-md py-2 text-xs tabular-nums transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/50 ${selected ? 'bg-accent font-semibold text-white' : hasData ? 'text-neutral-700 hover:bg-neutral-100 dark:text-neutral-200 dark:hover:bg-neutral-700' : 'bg-neutral-50 text-neutral-300 hover:bg-neutral-100 dark:bg-neutral-900/50 dark:text-neutral-600'} disabled:cursor-not-allowed disabled:opacity-25`}
                      aria-label={`${year}${hasData ? '' : ` · ${t.noYearData}`}`}
                    >
                      {year}
                    </button>
                  );
                })}
              </div>
            ) : (
              <div className="mt-2 grid grid-cols-7 text-center">
                {weekdayLabels.map((label, index) => <span key={`${label}-${index}`} className="py-1 text-[10px] font-semibold text-neutral-400">{label}</span>)}
                {days.map((day, index) => {
                  if (day === null) return <span key={`blank-${index}`} className="h-8" />;
                  const candidate = isoLocal(new Date(month.getFullYear(), month.getMonth(), day));
                  const disabled = outsideRange(candidate);
                  const selected = candidate === value;
                  const isToday = candidate === todayIso;
                  return (
                    <button
                      key={candidate}
                      type="button"
                      disabled={disabled}
                      onClick={() => choose(day)}
                      className={`mx-auto flex h-8 w-8 items-center justify-center rounded-md text-xs tabular-nums transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/50 ${selected ? 'bg-accent font-semibold text-white' : isToday ? 'bg-accent/10 font-semibold text-accent' : 'text-neutral-600 hover:bg-neutral-100 dark:text-neutral-300 dark:hover:bg-neutral-700'} disabled:cursor-not-allowed disabled:opacity-25`}
                      aria-pressed={selected}
                    >
                      {day}
                    </button>
                  );
                })}
              </div>
            )}
            <div className="mt-3 flex items-center justify-between border-t border-neutral-200 pt-2 dark:border-[rgba(148,163,184,0.18)]">
              {/* 清除与今天都复用同一 onChange 协议，不在组件内保留第二份已选状态。 */}
              <button type="button" onClick={() => { onChange(''); setOpen(false); }} className="text-xs text-neutral-500 transition-colors hover:text-accent">{t.clearDate}</button>
              <button type="button" disabled={outsideRange(todayIso)} onClick={() => { onChange(todayIso); setOpen(false); }} className="text-xs font-semibold text-accent transition-opacity hover:opacity-70 disabled:opacity-30">{t.today}</button>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* 菜单外点击关闭；独立 button 也让键盘焦点可离开弹层而不依赖全局事件监听。 */}
      {open && <button type="button" className="fixed inset-0 z-40 cursor-default" aria-label="Close calendar" onClick={() => setOpen(false)} />}
    </div>
  );
}

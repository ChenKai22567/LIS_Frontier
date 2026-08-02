'use client';

import { ArrowsUpDownIcon, CalendarIcon } from '@heroicons/react/24/outline';
import { useApp } from '@/components/AppProviders';
import { dateRange } from '@/lib/dateRanges';
import type { PaperQuery } from '@/types/api';

interface Props {
  query: PaperQuery;
  update: (patch: Partial<PaperQuery>) => void;
  total?: number;
  grandTotal?: number;
}

export function QuickFilters({ query, update, total, grandTotal }: Props) {
  const { t } = useApp();
  const sevenDays = dateRange(7);
  const thirtyDays = dateRange(30);
  const activeRange = !query.date_from && !query.date_to
    ? 'all'
    : query.date_from === sevenDays.date_from && query.date_to === sevenDays.date_to
      ? '7'
      : query.date_from === thirtyDays.date_from && query.date_to === thirtyDays.date_to
        ? '30'
        : 'custom';
  const pill = (active: boolean) => `rounded-full px-2 py-1 text-[11px] transition-colors sm:px-3 sm:text-xs ${active
    ? 'bg-accent text-white'
    : 'bg-white text-neutral-600 hover:bg-neutral-100 dark:bg-neutral-800 dark:hover:bg-neutral-700'}`;

  return (
    <div className="mt-5 grid gap-3 sm:flex sm:items-center sm:gap-6">
      <div className="flex shrink-0 items-center gap-1.5 sm:gap-2">
        <p className="flex items-center text-sm font-medium text-neutral-700 dark:text-neutral-300">
          <CalendarIcon className="mr-1 h-4 w-4" />{t.timeRange}
        </p>
        <div className="flex gap-1.5 sm:gap-2">
          <button type="button" onClick={() => update(sevenDays)} className={pill(activeRange === '7')} aria-pressed={activeRange === '7'}>{t.last7Days}</button>
          <button type="button" onClick={() => update(thirtyDays)} className={pill(activeRange === '30')} aria-pressed={activeRange === '30'}>{t.last30Days}</button>
          <button type="button" onClick={() => update({ date_from: '', date_to: '' })} className={pill(activeRange === 'all')} aria-pressed={activeRange === 'all'}>{t.allTime}</button>
        </div>
      </div>

      <div className="flex items-center justify-between gap-2 sm:contents">
        <div className="flex shrink-0 items-center gap-1.5 sm:gap-2">
          <p className="flex items-center text-sm font-medium text-neutral-700 dark:text-neutral-300">
            <ArrowsUpDownIcon className="mr-1 h-4 w-4" />{t.sortBy}
          </p>
          <div className="flex gap-1.5 sm:gap-2">
            <button type="button" onClick={() => update({ sort: 'published_desc' })} className={pill(query.sort === 'published_desc')} aria-pressed={query.sort === 'published_desc'}>{t.newestFirst}</button>
            <button type="button" onClick={() => update({ sort: 'published_asc' })} className={pill(query.sort === 'published_asc')} aria-pressed={query.sort === 'published_asc'}>{t.oldestFirst}</button>
            <button type="button" onClick={() => update({ sort: 'tier' })} className={pill(query.sort === 'tier')} aria-pressed={query.sort === 'tier'}>{t.tierFirst}</button>
          </div>
        </div>
        <p className="shrink-0 text-[11px] text-neutral-500 sm:hidden" aria-label={`${total ?? '—'} ${t.filteredResults}, ${t.total} ${grandTotal ?? '—'} ${t.results}`}><span className="tabular font-semibold text-primary">{total ?? '—'}</span>/<span className="tabular font-semibold text-primary">{grandTotal ?? '—'}</span></p>
        <p className="ml-auto hidden shrink-0 text-sm text-neutral-500 sm:block">
          <span className="tabular font-semibold text-primary">{total ?? '—'}</span> {t.filteredResults}
          <span className="mx-2 text-neutral-300">·</span>
          {t.total} <span className="tabular font-semibold text-primary">{grandTotal ?? '—'}</span> {t.results}
        </p>
      </div>
    </div>
  );
}

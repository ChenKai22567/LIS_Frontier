'use client';

import { AnimatePresence, motion } from 'framer-motion';
import { AdjustmentsHorizontalIcon, XMarkIcon } from '@heroicons/react/24/outline';
import { useApp } from '@/components/AppProviders';
import { StyledSelect, type StyledSelectOption } from '@/components/StyledSelect';
import { networkMethodLabel, poolLabel, tierLabel } from '@/lib/labels';
import type { PaperListResponse, PaperQuery } from '@/types/api';

interface Props {
  open: boolean;
  setOpen: (value: boolean) => void;
  query: PaperQuery;
  update: (patch: Partial<PaperQuery>) => void;
  facets: PaperListResponse['facets'];
  clear: () => void;
}

export function FilterPanel({ open, setOpen, query, update, facets, clear }: Props) {
  const { locale, t } = useApp();
  const active = ['date_from', 'date_to', 'journal', 'pool', 'tier', 'paper_type', 'source', 'network_method', 'has_abstract', 'has_translation']
    .filter((key) => Boolean(query[key as keyof PaperQuery])).length;

  const withAll = (items: StyledSelectOption[]): StyledSelectOption[] => [
    { value: '', label: t.all },
    ...items,
  ];
  const facetOptions = (items: Array<{ value: string; count: number }>, label = (value: string) => value) =>
    withAll(items.map((item) => ({ value: item.value, label: label(item.value), meta: String(item.count) })));
  const booleanOptions = withAll([
    { value: 'true', label: t.yes },
    { value: 'false', label: t.no },
  ]);
  const dateClass = 'control mt-1.5 min-h-10 !rounded-lg !py-2';
  return (
    <>
      <button type="button" onClick={() => setOpen(!open)} className={`inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border px-4 text-sm font-medium transition-all ${open || active ? 'border-accent bg-accent text-white' : 'border-neutral-200 bg-background text-neutral-600 hover:border-accent hover:text-accent'}`} aria-expanded={open}>
        <AdjustmentsHorizontalIcon className="h-4 w-4" />{t.filter}{active > 0 && <span className="tabular rounded bg-white/20 px-1.5 py-0.5 text-[11px]">{active}</span>}
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.section initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} className="col-span-full" aria-label={t.filter}>
            <div className="mt-4 rounded-xl border border-neutral-200 bg-neutral-50/80 p-4 dark:bg-neutral-900/40 sm:p-5">
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <label className="text-xs font-medium text-neutral-600">{t.dateFrom}<input type="date" value={query.date_from} onChange={(event) => update({ date_from: event.target.value })} className={dateClass} /></label>
                <label className="text-xs font-medium text-neutral-600">{t.dateTo}<input type="date" value={query.date_to} onChange={(event) => update({ date_to: event.target.value })} className={dateClass} /></label>
                <div className="text-xs font-medium text-neutral-600">{t.journal}<StyledSelect value={query.journal} onChange={(value) => update({ journal: value })} options={facetOptions(facets.journals)} ariaLabel={t.journal} /></div>
                <div className="text-xs font-medium text-neutral-600">{t.pool}<StyledSelect value={query.pool} onChange={(value) => update({ pool: value })} options={facetOptions(facets.pools, (value) => poolLabel(value, locale))} ariaLabel={t.pool} /></div>
                <div className="text-xs font-medium text-neutral-600">{t.tier}<StyledSelect value={query.tier} onChange={(value) => update({ tier: value })} options={facetOptions(facets.tiers, (value) => tierLabel(value, locale))} ariaLabel={t.tier} /></div>
                <div className="text-xs font-medium text-neutral-600">{t.type}<StyledSelect value={query.paper_type} onChange={(value) => update({ paper_type: value })} options={facetOptions(facets.types)} ariaLabel={t.type} /></div>
                <div className="text-xs font-medium text-neutral-600">{t.source}<StyledSelect value={query.source} onChange={(value) => update({ source: value })} options={facetOptions(facets.sources)} ariaLabel={t.source} /></div>
                <div className="text-xs font-medium text-neutral-600">{t.networkMethod}<StyledSelect value={query.network_method} onChange={(value) => update({ network_method: value })} options={facetOptions(facets.network_methods || [], (value) => networkMethodLabel(value, locale))} ariaLabel={t.networkMethod} /></div>
                <div className="text-xs font-medium text-neutral-600">{t.abstractState}<StyledSelect value={query.has_abstract} onChange={(value) => update({ has_abstract: value })} options={booleanOptions} ariaLabel={t.abstractState} /></div>
                <div className="text-xs font-medium text-neutral-600">{t.translationState}<StyledSelect value={query.has_translation} onChange={(value) => update({ has_translation: value })} options={booleanOptions} ariaLabel={t.translationState} /></div>
              </div>
              <div className="mt-4 flex justify-end">
                <button type="button" onClick={clear} className="inline-flex items-center gap-1.5 text-xs font-medium text-neutral-500 transition-colors hover:text-accent"><XMarkIcon className="h-3.5 w-3.5" />{t.clear}</button>
              </div>
            </div>
          </motion.section>
        )}
      </AnimatePresence>
    </>
  );
}

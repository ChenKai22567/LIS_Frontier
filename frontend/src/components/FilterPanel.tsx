'use client';

import { AnimatePresence, motion } from 'framer-motion';
import { AdjustmentsHorizontalIcon, XMarkIcon } from '@heroicons/react/24/outline';
import { useApp } from '@/components/AppProviders';
import { StyledDatePicker } from '@/components/StyledDatePicker';
import { StyledMultiSelect, type StyledMultiSelectOption } from '@/components/StyledMultiSelect';
import { StyledSelect, type StyledSelectOption } from '@/components/StyledSelect';
import { isoLocal } from '@/lib/dateRanges';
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
  const splitValues = (value: string) => value.split(',').map((item) => item.trim()).filter(Boolean);
  const selectedPools = splitValues(query.pool);
  const selectedJournals = splitValues(query.journal);
  const selectedTiers = splitValues(query.tier);
  const selectedMethods = splitValues(query.network_method);
  const selectedLabel = (count: number) => t.selectedCount.replace('{count}', String(count));
  const multiOptions = (
    items: Array<{ value: string; count: number; group?: string }>,
    label = (value: string) => value,
    description?: (group: string) => string,
  ): StyledMultiSelectOption[] => items.map((item) => ({
    value: item.value,
    label: label(item.value),
    meta: String(item.count),
    description: item.group && description ? description(item.group) : undefined,
  }));
  const journalFacets = facets.journals.filter((item) => (
    selectedJournals.includes(item.value)
    || selectedPools.length === 0
    || Boolean(item.group && selectedPools.includes(item.group))
  ));
  const tierOrder = new Map([['core', 0], ['proxy', 1], ['eco', 2], ['other', 3]]);
  const tierFacets = [...facets.tiers].sort((left, right) => (
    (tierOrder.get(left.value) ?? 99) - (tierOrder.get(right.value) ?? 99)
  ));
  const updateMulti = (field: 'journal' | 'pool' | 'tier' | 'network_method', values: string[]) => {
    update({ [field]: values.join(',') });
  };
  const updateJournals = (values: string[]) => {
    const journalPools = facets.journals
      .filter((item) => values.includes(item.value) && item.group)
      .map((item) => item.group as string);
    update({
      journal: values.join(','),
      pool: [...new Set([...selectedPools, ...journalPools])].join(','),
    });
  };
  const today = isoLocal(new Date());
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
                <div className="col-span-full grid grid-cols-2 gap-3 sm:contents">
                  <div className="min-w-0 text-xs font-medium text-neutral-600">
                    {t.dateFrom}
                    <StyledDatePicker value={query.date_from} onChange={(value) => update({ date_from: value })} ariaLabel={t.dateFrom} placeholder={t.all} max={query.date_to || today} availableYears={facets.years.map((item) => Number(item.value))} />
                  </div>
                  <div className="min-w-0 text-xs font-medium text-neutral-600">
                    {t.dateTo}
                    <StyledDatePicker value={query.date_to} onChange={(value) => update({ date_to: value })} ariaLabel={t.dateTo} placeholder={t.all} min={query.date_from} max={today} align="right" availableYears={facets.years.map((item) => Number(item.value))} />
                  </div>
                </div>
                <div className="col-span-full min-w-0 text-xs font-medium text-neutral-600 sm:col-span-1">
                  {t.pool}
                  <StyledMultiSelect values={selectedPools} onChange={(values) => updateMulti('pool', values)} options={multiOptions(facets.pools, (value) => poolLabel(value, locale))} ariaLabel={t.pool} allLabel={t.all} selectedLabel={selectedLabel} doneLabel={t.done} emptyLabel={t.noOptions} />
                </div>
                <div className="col-span-full min-w-0 text-xs font-medium text-neutral-600 sm:col-span-1">
                  <span className="flex items-center justify-between gap-2"><span>{t.journal}</span><span className="truncate text-[10px] font-normal text-accent">{t.journalPoolLinked}</span></span>
                  <StyledMultiSelect values={selectedJournals} onChange={updateJournals} options={multiOptions(journalFacets, (value) => value, (group) => poolLabel(group, locale))} ariaLabel={t.journal} allLabel={t.all} selectedLabel={selectedLabel} doneLabel={t.done} searchable searchPlaceholder={t.searchOptions} emptyLabel={t.noOptions} />
                </div>
                <div className="col-span-full grid grid-cols-2 gap-3 sm:contents">
                  <div className="min-w-0 text-xs font-medium text-neutral-600">
                    {t.tier}
                    <StyledMultiSelect values={selectedTiers} onChange={(values) => updateMulti('tier', values)} options={multiOptions(tierFacets, (value) => tierLabel(value, locale))} ariaLabel={t.tier} allLabel={t.all} selectedLabel={selectedLabel} doneLabel={t.done} emptyLabel={t.noOptions} />
                  </div>
                  <div className="min-w-0 text-xs font-medium text-neutral-600">{t.type}<StyledSelect value={query.paper_type} onChange={(value) => update({ paper_type: value })} options={facetOptions(facets.types)} ariaLabel={t.type} /></div>
                  <div className="min-w-0 text-xs font-medium text-neutral-600">{t.source}<StyledSelect value={query.source} onChange={(value) => update({ source: value })} options={facetOptions(facets.sources)} ariaLabel={t.source} /></div>
                  <div className="min-w-0 text-xs font-medium text-neutral-600">
                    {t.networkMethod}
                    <StyledMultiSelect values={selectedMethods} onChange={(values) => updateMulti('network_method', values)} options={multiOptions(facets.network_methods || [], (value) => networkMethodLabel(value, locale))} ariaLabel={t.networkMethod} allLabel={t.all} selectedLabel={selectedLabel} doneLabel={t.done} emptyLabel={t.noOptions} />
                  </div>
                  <div className="min-w-0 text-xs font-medium text-neutral-600">{t.abstractState}<StyledSelect value={query.has_abstract} onChange={(value) => update({ has_abstract: value })} options={booleanOptions} ariaLabel={t.abstractState} /></div>
                  <div className="min-w-0 text-xs font-medium text-neutral-600">{t.translationState}<StyledSelect value={query.has_translation} onChange={(value) => update({ has_translation: value })} options={booleanOptions} ariaLabel={t.translationState} /></div>
                </div>
              </div>
              <div className="mt-4 flex justify-end">
                <button type="button" onClick={() => { clear(); setOpen(false); }} className="inline-flex items-center gap-1.5 text-xs font-medium text-neutral-500 transition-colors hover:text-accent"><XMarkIcon className="h-3.5 w-3.5" />{t.clear}</button>
              </div>
            </div>
          </motion.section>
        )}
      </AnimatePresence>
    </>
  );
}

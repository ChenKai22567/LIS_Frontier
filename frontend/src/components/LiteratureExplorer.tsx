'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { MagnifyingGlassIcon } from '@heroicons/react/24/outline';
import { useApp } from '@/components/AppProviders';
import { FilterPanel } from '@/components/FilterPanel';
import { PaperCard } from '@/components/PaperCard';
import { QuickFilters } from '@/components/QuickFilters';
import { StatusPanel } from '@/components/StatusPanel';
import { StyledSelect } from '@/components/StyledSelect';
import { fetchLatestRun, fetchPapers, fetchStats } from '@/lib/api';
import { dateRange } from '@/lib/dateRanges';
import type { IngestionRun, PaperListResponse, PaperQuery, Stats } from '@/types/api';

const emptyFacets: PaperListResponse['facets'] = { journals: [], pools: [], years: [], tiers: [], types: [], sources: [], network_methods: [] };
const initialQuery: PaperQuery = {
  q: '', date_from: '', date_to: '', journal: '', pool: '', tier: '', paper_type: '', source: '',
  network_method: '', has_abstract: '', has_translation: '', sort: 'tier', page: 1, page_size: 25,
};

function defaultQuery(pageSize = 25): PaperQuery {
  return { ...initialQuery, ...dateRange(7), page_size: pageSize };
}

function formatPageNumber(value: number): string {
  return String(value).padStart(2, '0');
}

export function LiteratureExplorer() {
  const { locale, t } = useApp();
  const [query, setQuery] = useState<PaperQuery>(initialQuery);
  const [defaultPageSize, setDefaultPageSize] = useState(25);
  const [initialized, setInitialized] = useState(false);
  const [filterOpen, setFilterOpen] = useState(false);
  const [data, setData] = useState<PaperListResponse | null>(null);
  const [stats, setStats] = useState<Stats | null>(null);
  const [run, setRun] = useState<IngestionRun | null | undefined>(undefined);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const responsivePageSize = window.matchMedia('(max-width: 639px)').matches ? 10 : 25;
    const baseline = defaultQuery(responsivePageSize);
    const fromUrl = { ...baseline };
    Object.keys(baseline).forEach((key) => {
      const value = params.get(key);
      if (value !== null) {
        if (key === 'page' || key === 'page_size') fromUrl[key] = Number(value) as never;
        else fromUrl[key as keyof PaperQuery] = value as never;
      }
    });
    setDefaultPageSize(responsivePageSize);
    setQuery(fromUrl);
    setInitialized(true);
  }, []);

  useEffect(() => {
    if (!initialized) return;
    const controller = new AbortController();
    Promise.all([fetchStats(controller.signal), fetchLatestRun(controller.signal)])
      .then(([statsValue, runValue]) => { setStats(statsValue); setRun(runValue); })
      .catch((reason: unknown) => { if ((reason as Error).name !== 'AbortError') setRun(null); });
    return () => controller.abort();
  }, [initialized, reload]);

  useEffect(() => {
    if (!initialized) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      setLoading(true);
      setError(false);
      fetchPapers(query, controller.signal)
        .then(setData)
        .catch((reason: unknown) => { if ((reason as Error).name !== 'AbortError') setError(true); })
        .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    }, 220);
    const params = new URLSearchParams();
    const baseline = defaultQuery(defaultPageSize);
    Object.entries(query).forEach(([key, value]) => {
      const defaultValue = baseline[key as keyof PaperQuery];
      if (value !== '' && value !== defaultValue) params.set(key, String(value));
    });
    window.history.replaceState(null, '', `${window.location.pathname}${params.size ? `?${params}` : ''}`);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [defaultPageSize, initialized, query, reload]);

  const update = useCallback((patch: Partial<PaperQuery>) => {
    setQuery((current) => ({ ...current, ...patch, page: patch.page ?? 1 }));
  }, []);
  const clear = useCallback(() => setQuery((current) => ({ ...defaultQuery(defaultPageSize), q: current.q })), [defaultPageSize]);
  const totalPages = useMemo(() => Math.max(1, Math.ceil((data?.total || 0) / query.page_size)), [data?.total, query.page_size]);
  const pageOptions = useMemo(
    () => Array.from({ length: totalPages }, (_, index) => {
      const page = index + 1;
      return { value: String(page), label: `${t.page} ${formatPageNumber(page)} / ${formatPageNumber(totalPages)}` };
    }),
    [t.page, totalPages],
  );
  const pageSizeOptions = useMemo(
    () => [10, 25, 50, 100].map((size) => ({
      value: String(size),
      label: locale === 'zh' ? `每页 ${size} 篇` : `${size} per page`,
    })),
    [locale],
  );

  return (
    <main id="main-content" className="mx-auto max-w-6xl px-4 pb-8 pt-12 sm:px-6 sm:pt-16 lg:px-8 lg:pt-20">
      <section>
        <p className="mb-3 text-sm font-medium text-accent">Library & Information Science</p>
        <h1 className="max-w-3xl text-balance font-serif text-4xl font-semibold tracking-tight text-primary sm:text-5xl">{t.title}</h1>
        <p className="mt-4 max-w-2xl text-pretty text-base leading-7 text-neutral-600 dark:text-neutral-500">{t.intro}</p>
      </section>

      <section className="mt-10" aria-label={t.library}>
        <div className="grid grid-cols-[1fr_auto] gap-3">
          <label className="relative block">
            <span className="sr-only">{t.search}</span>
            <MagnifyingGlassIcon className="pointer-events-none absolute left-4 top-1/2 h-5 w-5 -translate-y-1/2 text-neutral-400" />
            <input value={query.q} onChange={(event) => update({ q: event.target.value })} placeholder={t.search} className="control min-h-11 !pl-12 !pr-4 text-base" />
          </label>
          <FilterPanel open={filterOpen} setOpen={setFilterOpen} query={query} update={update} facets={data?.facets || emptyFacets} clear={clear} />
        </div>

        <QuickFilters query={query} update={update} total={data?.total} grandTotal={stats?.papers} />

        <div className="mt-7 space-y-5 sm:mt-8" aria-live="polite">
          {loading ? Array.from({ length: 3 }).map((_, index) => <PaperSkeleton key={index} />) : error ? (
            <State title={t.errorTitle} text={t.errorText}><button type="button" onClick={() => setReload((value) => value + 1)} className="action-button mt-4">{t.retry}</button></State>
          ) : !data?.items.length ? (
            <State title={t.emptyTitle} text={t.emptyText} />
          ) : data.items.map((paper) => <PaperCard key={paper.id} paper={paper} />)}
        </div>

        {!loading && !error && data && data.total > 0 && (
          <nav className="mt-9 grid grid-cols-[minmax(0,1fr)_9rem_minmax(0,1fr)] items-center gap-2 border-t border-neutral-200 pt-5 sm:grid-cols-[auto_minmax(0,10rem)_minmax(0,9rem)_auto]" aria-label="Pagination">
            <button type="button" disabled={query.page <= 1} onClick={() => update({ page: query.page - 1 })} className="action-button order-1 min-h-10 justify-self-start justify-center disabled:cursor-not-allowed disabled:opacity-40">{t.previous}</button>
            <StyledSelect
              value={String(query.page)}
              options={pageOptions}
              onChange={(value) => update({ page: Number(value) })}
              ariaLabel={`${t.page} ${formatPageNumber(query.page)} / ${formatPageNumber(totalPages)}`}
              wrapperClassName="!mt-0 order-2 w-36 min-w-0 justify-self-center"
            />
            <StyledSelect
              value={String(query.page_size)}
              options={pageSizeOptions}
              onChange={(value) => update({ page_size: Number(value) })}
              ariaLabel={t.pageSize}
              wrapperClassName="!mt-0 order-4 col-span-3 w-36 min-w-0 justify-self-center sm:order-3 sm:col-span-1"
            />
            <button type="button" disabled={query.page >= totalPages} onClick={() => update({ page: query.page + 1 })} className="action-button order-3 min-h-10 justify-self-end justify-center disabled:cursor-not-allowed disabled:opacity-40 sm:order-4">{t.next}</button>
          </nav>
        )}
      </section>

      <div className="mt-20"><StatusPanel run={run} stats={stats} /></div>
    </main>
  );
}

function PaperSkeleton() {
  return <div className="paper-card p-6"><div className="skeleton h-6 w-4/5" /><div className="skeleton mt-3 h-4 w-2/5" /><div className="skeleton mt-5 h-16 w-full" /><div className="mt-4 flex gap-2"><div className="skeleton h-7 w-16" /><div className="skeleton h-7 w-20" /></div></div>;
}

function State({ title, text, children }: { title: string; text: string; children?: React.ReactNode }) {
  return <div className="rounded-xl border border-dashed border-neutral-300 px-6 py-14 text-center"><h2 className="font-serif text-xl font-semibold text-primary">{title}</h2><p className="mt-2 text-sm text-neutral-500">{text}</p>{children}</div>;
}

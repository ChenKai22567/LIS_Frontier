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
import type { IngestionRun, PaperListResponse, PaperQuery, Stats } from '@/types/api';

const emptyFacets: PaperListResponse['facets'] = { journals: [], pools: [], tiers: [], types: [], sources: [], network_methods: [] };
const defaults: PaperQuery = {
  q: '', date_from: '', date_to: '', journal: '', pool: '', tier: '', paper_type: '', source: '',
  network_method: '', has_abstract: '', has_translation: '', sort: 'published_desc', page: 1, page_size: 25,
};

export function LiteratureExplorer() {
  const { t } = useApp();
  const [query, setQuery] = useState<PaperQuery>(defaults);
  const [filterOpen, setFilterOpen] = useState(false);
  const [data, setData] = useState<PaperListResponse | null>(null);
  const [stats, setStats] = useState<Stats | null>(null);
  const [run, setRun] = useState<IngestionRun | null | undefined>(undefined);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const fromUrl = { ...defaults };
    Object.keys(defaults).forEach((key) => {
      const value = params.get(key);
      if (value !== null) {
        if (key === 'page' || key === 'page_size') fromUrl[key] = Number(value) as never;
        else fromUrl[key as keyof PaperQuery] = value as never;
      }
    });
    setQuery(fromUrl);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([fetchStats(controller.signal), fetchLatestRun(controller.signal)])
      .then(([statsValue, runValue]) => { setStats(statsValue); setRun(runValue); })
      .catch((reason: unknown) => { if ((reason as Error).name !== 'AbortError') setRun(null); });
    return () => controller.abort();
  }, [reload]);

  useEffect(() => {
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
    Object.entries(query).forEach(([key, value]) => {
      const defaultValue = defaults[key as keyof PaperQuery];
      if (value !== '' && value !== defaultValue) params.set(key, String(value));
    });
    window.history.replaceState(null, '', `${window.location.pathname}${params.size ? `?${params}` : ''}`);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [query, reload]);

  const update = useCallback((patch: Partial<PaperQuery>) => {
    setQuery((current) => ({ ...current, ...patch, page: patch.page ?? 1 }));
  }, []);
  const clear = useCallback(() => setQuery((current) => ({ ...defaults, q: current.q, sort: current.sort })), []);
  const totalPages = useMemo(() => Math.max(1, Math.ceil((data?.total || 0) / query.page_size)), [data?.total, query.page_size]);
  const pageOptions = useMemo(
    () => Array.from({ length: totalPages }, (_, index) => {
      const page = index + 1;
      return { value: String(page), label: `${t.page} ${page} / ${totalPages}` };
    }),
    [t.page, totalPages],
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

        <div className="mt-5 space-y-5" aria-live="polite">
          {loading ? Array.from({ length: 3 }).map((_, index) => <PaperSkeleton key={index} />) : error ? (
            <State title={t.errorTitle} text={t.errorText}><button type="button" onClick={() => setReload((value) => value + 1)} className="action-button mt-4">{t.retry}</button></State>
          ) : !data?.items.length ? (
            <State title={t.emptyTitle} text={t.emptyText} />
          ) : data.items.map((paper) => <PaperCard key={paper.id} paper={paper} />)}
        </div>

        {!loading && !error && data && data.total > 0 && (
          <nav className="mt-8 grid grid-cols-[auto_minmax(0,10rem)_auto] items-center justify-between gap-2 border-t border-neutral-200 pt-5 sm:grid-cols-[auto_11rem_auto]" aria-label="Pagination">
            <button type="button" disabled={query.page <= 1} onClick={() => update({ page: query.page - 1 })} className="action-button disabled:cursor-not-allowed disabled:opacity-40">{t.previous}</button>
            <StyledSelect
              value={String(query.page)}
              options={pageOptions}
              onChange={(value) => update({ page: Number(value) })}
              ariaLabel={`${t.page} ${query.page} / ${totalPages}`}
              wrapperClassName="!mt-0 min-w-0"
            />
            <button type="button" disabled={query.page >= totalPages} onClick={() => update({ page: query.page + 1 })} className="action-button disabled:cursor-not-allowed disabled:opacity-40">{t.next}</button>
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

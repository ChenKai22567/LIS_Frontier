'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { MagnifyingGlassIcon } from '@heroicons/react/24/outline';
import { useApp } from '@/components/AppProviders';
import { FilterPanel } from '@/components/FilterPanel';
import { useReader } from '@/components/ReaderProvider';
import { PaperCard } from '@/components/PaperCard';
import { QuickFilters } from '@/components/QuickFilters';
import { StatusPanel } from '@/components/StatusPanel';
import { StyledSelect } from '@/components/StyledSelect';
import { fetchLatestRun, fetchPapers, fetchStats } from '@/lib/api';
import { dateRange } from '@/lib/dateRanges';
import type { IngestionRun, PaperListResponse, PaperQuery, Stats } from '@/types/api';

// 首次请求返回前仍需给筛选面板稳定的数据形状，避免各 facet 到处增加可空分支。
const emptyFacets: PaperListResponse['facets'] = {
  journals: [], pools: [], jcr_quartiles: [], scu_social_tiers: [],
  years: [], tiers: [], types: [], sources: [], network_methods: [],
};
// initialQuery 是无日期约束的结构模板；真正的产品默认值由 defaultQuery 叠加“近 7 天”。
const initialQuery: PaperQuery = {
  favorites_only: '', q: '', date_from: '', date_to: '', journal: '', pool: '', tier: '', paper_type: '', source: '',
  jcr_quartile: '', scu_social_tier: '',
  network_method: '', has_abstract: '', has_translation: '', sort: 'tier', page: 1, page_size: 25,
};

/** 依据当前设备选定默认分页大小，同时统一首页首次进入和“清除筛选”的默认条件。 */
function defaultQuery(pageSize = 25): PaperQuery {
  return { ...initialQuery, ...dateRange(7), page_size: pageSize };
}

/** 页码补零只作用于视觉标签，传给 API 的页码仍保持 number，避免改变分页协议。 */
function formatPageNumber(value: number): string {
  return String(value).padStart(2, '0');
}

/**
 * 文献库首页的状态编排器：负责 URL、筛选查询、分页及采集统计，卡片只负责单篇展示。
 * 数据请求均可取消，快速输入或离开页面时旧响应不会覆盖更新后的筛选结果。
 */
export function LiteratureExplorer() {
  const { email, ready, revision, refresh } = useReader();
  const [manualDate, setManualDate] = useState(false);
  const [owner, setOwner] = useState<string | null>(null);
  const lastQuery = useRef<PaperQuery | null>(null);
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
    // URL 优先于默认值，使分享链接和刷新页面都能完整恢复筛选；移动端仅在 URL 未指定时默认 10 条。
    const params = new URLSearchParams(window.location.search);
    const responsivePageSize = window.matchMedia('(max-width: 639px)').matches ? 10 : 25;
    const baseline = defaultQuery(responsivePageSize);
    const fromUrl = { ...baseline };
    Object.keys(baseline).forEach((key) => {
      const value = params.get(key);
      if (value !== null) {
        // URLSearchParams 只返回字符串，分页字段在进入状态前显式恢复为 number。
        if (key === 'page' || key === 'page_size') fromUrl[key] = Number(value) as never;
        else fromUrl[key as keyof PaperQuery] = value as never;
      }
    });
    const manual = params.has('date_from') || params.has('date_to') || params.get('date_mode') === 'manual';
    fromUrl.favorites_only = params.get('favorites_only') === 'true' ? 'true' : '';
    if (manual || fromUrl.favorites_only) {
      fromUrl.date_from = params.get('date_from') || '';
      fromUrl.date_to = params.get('date_to') || '';
    }
    setManualDate(manual);
    setDefaultPageSize(responsivePageSize);
    setQuery(fromUrl);
    setInitialized(true);
  }, []);

  useEffect(() => {
    if (!initialized) return;
    // 累计统计与最近批次互不依赖，并行请求能缩短采集状态区域的等待时间。
    const controller = new AbortController();
    Promise.all([fetchStats(controller.signal), fetchLatestRun(controller.signal)])
      .then(([statsValue, runValue]) => { setStats(statsValue); setRun(runValue); })
      .catch((reason: unknown) => { if ((reason as Error).name !== 'AbortError') setRun(null); });
    return () => controller.abort();
  }, [initialized, reload]);

  useEffect(() => {
    if (!initialized || !ready) return;
    if (!email && query.favorites_only) {
      setData(null);
      setQuery(current => ({ ...current, favorites_only: '', page: 1, ...(manualDate ? {} : dateRange(7)) }));
      return;
    }
    const controller = new AbortController();
    // 220ms 防抖覆盖连续输入和多选连点，减少无意义 API 请求但仍保持即时感。
    const timer = window.setTimeout(() => {
      if (lastQuery.current !== query) setLoading(true);
      lastQuery.current = query;
      setError(false);
      fetchPapers(query, controller.signal)
        .then(value => {
          if (controller.signal.aborted) return;
          const lastPage = Math.max(1, Math.ceil(value.total / query.page_size));
          if (query.favorites_only && query.page > lastPage) {
            setQuery(current => ({ ...current, page: lastPage }));
          } else { setData(value); setOwner(email); }
        })
        .catch((reason: Error) => {
          if (reason.message === 'unauthorized') void refresh();
          else if (!controller.signal.aborted) setError(true);
        })
        .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    }, 220);
    // 查询串只记录偏离产品默认值的字段，让 URL 保持短小，同时仍能精确复现当前结果。
    const params = new URLSearchParams();
    const baseline = defaultQuery(defaultPageSize);
    Object.entries(query).forEach(([key, value]) => {
      const defaultValue = baseline[key as keyof PaperQuery];
      if (key === 'date_from' || key === 'date_to') {
        if (manualDate && value) params.set(key, String(value));
        return;
      }
      if (value !== '' && value !== defaultValue) params.set(key, String(value));
    });
    if (manualDate && !query.date_from && !query.date_to) params.set('date_mode', 'manual');
    window.history.replaceState(null, '', `${window.location.pathname}${params.size ? `?${params}` : ''}${window.location.hash}`);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [defaultPageSize, initialized, query, reload, email, ready, revision, manualDate, refresh]);

  // 除显式翻页外，任何条件变化都回到第一页，防止新结果页数不足时出现假空页。
  const update = useCallback((patch: Partial<PaperQuery>) => {
    const dates = 'date_from' in patch || 'date_to' in patch;
    if (dates) setManualDate(true);
    const implicit = 'favorites_only' in patch && !manualDate
      ? (patch.favorites_only ? { date_from: '', date_to: '' } : dateRange(7)) : {};
    setQuery((current) => ({ ...current, ...implicit, ...patch, page: patch.page ?? 1 }));
  }, [manualDate]);
  // 清除高级条件时保留用户正在搜索的关键词，避免“清筛选”意外抹掉主要检索意图。
  const clear = useCallback(() => {
    setManualDate(false);
    setQuery((current) => ({ ...defaultQuery(defaultPageSize), q: current.q }));
  }, [defaultPageSize]);
  // 即使总数为零也保留第 1 页，选择器始终拥有合法值且无需额外空状态分支。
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

        <QuickFilters query={query} update={update} total={query.favorites_only && owner !== email ? undefined : data?.total} grandTotal={stats?.papers} />

        <div className="mt-7 space-y-5 sm:mt-8" aria-live="polite">
          {/* 同一区域依次承载骨架、错误、空结果和列表，aria-live 会把状态变化通知给读屏用户。 */}
          {loading || (!error && query.favorites_only && (!email || email !== owner)) ? Array.from({ length: 3 }).map((_, index) => <PaperSkeleton key={index} />) : error ? (
            <State title={t.errorTitle} text={t.errorText}><button type="button" onClick={() => setReload((value) => value + 1)} className="action-button mt-4">{t.retry}</button></State>
          ) : !data?.items.length ? (
            <State title={t.emptyTitle} text={t.emptyText} />
          ) : data.items.map((paper) => <PaperCard key={paper.id} paper={owner === email ? paper : { ...paper, is_favorite: false }}
            onSaved={saved => setData(current => current && ({ ...current, items: current.items.map(
              item => item.id === paper.id ? { ...item, is_favorite: saved } : item
            ) }))} />)}
        </div>

        {!loading && !error && data && data.total > 0 && (!query.favorites_only || owner === email) && (
          /* 两个下拉控件共用 StyledSelect，保证页码、每页数量与筛选下拉具有一致的触达面积。 */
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

/** 固定高度的列表骨架减少数据加载完成时的累计布局偏移。 */
function PaperSkeleton() {
  return <div className="paper-card p-6"><div className="skeleton h-6 w-4/5" /><div className="skeleton mt-3 h-4 w-2/5" /><div className="skeleton mt-5 h-16 w-full" /><div className="mt-4 flex gap-2"><div className="skeleton h-7 w-16" /><div className="skeleton h-7 w-20" /></div></div>;
}

/** 错误和空结果共享同一版式，children 仅用于错误态挂载重试动作。 */
function State({ title, text, children }: { title: string; text: string; children?: React.ReactNode }) {
  return <div className="rounded-xl border border-dashed border-neutral-300 px-6 py-14 text-center"><h2 className="font-serif text-xl font-semibold text-primary">{title}</h2><p className="mt-2 text-sm text-neutral-500">{text}</p>{children}</div>;
}

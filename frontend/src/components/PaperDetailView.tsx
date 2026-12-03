'use client';

import { useEffect, useState } from 'react';
import { FavoriteButton, useReader } from '@/components/ReaderProvider';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { ArrowLeftIcon, ArrowTopRightOnSquareIcon, ClipboardDocumentIcon } from '@heroicons/react/24/outline';
import { useApp } from '@/components/AppProviders';
import { fetchPaper } from '@/lib/api';
import { formatCount, formatDate, formatDateTime, jcrVersionLabel, networkMethodLabel, poolLabel, scuSocialTierLabel, tierLabel } from '@/lib/labels';
import type { PaperDetail } from '@/types/api';

/**
 * 静态详情页从查询串读取 UUID，再调用只读 API 获取完整记录；这种形式兼容 Next.js `output: export`。
 * 页面只渲染纯文本字段，外部元数据即使含 HTML 片段也不会被当作可执行标记注入 DOM。
 */
export function PaperDetailView() {
  const { email, revision } = useReader();
  const [owner, setOwner] = useState<string | null>(null);
  const params = useSearchParams();
  const id = params.get('id') || '';
  const { locale, t } = useApp();
  const [paper, setPaper] = useState<PaperDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);

  useEffect(() => {
    // 缺少 id 时直接进入错误态，避免向 `/papers/` 发出没有意义且可能命中列表路由的请求。
    if (!id) { setLoading(false); setError(true); return; }
    const controller = new AbortController();
    fetchPaper(id, controller.signal)
      .then(value => { if (!controller.signal.aborted) { setPaper(value); setOwner(email); setError(false); } })
      .catch((reason: unknown) => { if ((reason as Error).name !== 'AbortError') setError(true); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    // 切换详情链接或离开页面时取消旧请求，防止迟到响应覆盖当前文献。
    return () => controller.abort();
  }, [id, email, revision]);

  if (loading || (paper && paper.id !== id && !error)) return <DetailSkeleton />;
  if (error || !paper) return <main id="main-content" className="mx-auto max-w-4xl px-4 py-20 text-center"><h1 className="font-serif text-3xl font-semibold">{t.notFound}</h1><Link href="/" className="action-button mt-6"><ArrowLeftIcon className="h-4 w-4" />{t.back}</Link></main>;

  // 中文界面优先译题，但译题缺失时无缝回退原题，避免出现空标题。
  const primaryTitle = locale === 'zh' && paper.title_zh ? paper.title_zh : paper.title;
  const jcrRanks = paper.jcr_ranks ?? [];
  return (
    <main id="main-content" className="mx-auto max-w-4xl px-4 pb-12 pt-12 sm:px-6 sm:pt-16 lg:px-8 lg:pt-20">
      <Link href="/" className="inline-flex items-center gap-2 text-sm font-medium text-neutral-500 transition-colors hover:text-accent"><ArrowLeftIcon className="h-4 w-4" />{t.back}</Link>
      <article className="mt-8">
        <div className="flex flex-col items-start justify-between gap-3 sm:flex-row sm:gap-5">
          <h1 className="text-balance font-serif text-3xl font-semibold leading-tight tracking-tight text-primary sm:text-4xl">{primaryTitle}</h1>
          <div className="flex w-full shrink-0 flex-wrap items-center justify-start gap-2 pt-1 sm:w-auto sm:justify-end sm:pt-2">
            <span className="tag !text-accent">{tierLabel(paper.tier, locale)}</span>
            <span className="tag">{poolLabel(paper.pool, locale)}</span>
            <span className="tabular text-sm font-medium text-neutral-500">{paper.year || '—'}</span>
          </div>
        </div>
        {/* 仅在主标题使用译题时补充一次原题，英文界面不会重复显示同一内容。 */}
        {primaryTitle !== paper.title && <p className="mt-4 text-lg leading-relaxed text-neutral-500">{paper.title}</p>}
        <p className="mt-5 leading-7 text-neutral-600 dark:text-neutral-500">{paper.authors.join(', ')}</p>
        <p className="mt-1 font-medium text-accent">{paper.journal_name}</p>
        <div className="paper-actions mt-6 flex flex-wrap gap-2 [--paper-action-icon-size:1rem]">
          {paper.canonical_url && <a href={paper.canonical_url} target="_blank" rel="noreferrer" className="action-button"><ArrowTopRightOnSquareIcon />{t.original}</a>}
          <FavoriteButton id={paper.id} saved={owner === email && paper.is_favorite} onSaved={saved => setPaper({ ...paper, is_favorite: saved })} />
          <span className="action-tag !text-neutral-600 dark:!text-neutral-400">{paper.paper_type}</span>
          {(paper.method_tags || []).map((tag) => <span key={tag} className="action-tag">{networkMethodLabel(tag, locale)}</span>)}
        </div>

        <DetailSection title={t.abstract}>
          {/* 详情页有足够空间展示双语摘要；中文摘要在前，原文以分隔线明确区分来源语言。 */}
          {paper.abstract_zh && locale === 'zh' && <p>{paper.abstract_zh}</p>}
          {paper.abstract && <p className={paper.abstract_zh && locale === 'zh' ? 'mt-5 border-t border-neutral-200 pt-5 text-neutral-500' : ''}>{paper.abstract}</p>}
          {!paper.abstract && !paper.abstract_zh && <p className="text-neutral-500">{t.noAbstract}</p>}
        </DetailSection>

        <DetailSection title={t.metadata}>
          <dl className="grid gap-x-8 gap-y-4 sm:grid-cols-2">
            <Meta label="DOI" value={paper.doi || '—'} />
            <Meta label={t.published} value={formatDate(paper.publication_date, locale)} />
            <Meta label={t.discovered} value={formatDateTime(paper.discovered_at, locale)} />
            <Meta label={t.citations} value={formatCount(paper.citation_count)} />
            <Meta label={t.source} value={paper.source_names.join(', ') || paper.primary_source} />
            <Meta label="Abstract source" value={paper.abstract_source || '—'} />
            {paper.scu_social_tier && <Meta label={t.scuSocialTier} value={scuSocialTierLabel(paper.scu_social_tier, locale)} />}
            {jcrRanks.length > 0 && (
              <div className="sm:col-span-2">
                <dt className="text-xs font-medium text-neutral-500">{t.jcrQuartile}</dt>
                <dd className="mt-1 max-w-xl">
                  <ul className="space-y-1">
                    {jcrRanks.map(({ category, quartile }) => (
                      <li key={category} className="flex items-baseline justify-between gap-4">
                        <span className="min-w-0 break-words text-primary">{category}</span>
                        <span className="tabular shrink-0 font-medium text-primary">{quartile}</span>
                      </li>
                    ))}
                  </ul>
                  {paper.jcr_version && <p className="mt-1.5 text-xs text-neutral-500">{jcrVersionLabel(paper.jcr_version, locale)}</p>}
                </dd>
              </div>
            )}
          </dl>
        </DetailSection>

        <DetailSection title={t.keywords}>
          <div className="flex flex-wrap gap-2">{paper.keywords.length ? paper.keywords.map((keyword) => <span key={keyword} className="tag">{keyword}</span>) : <span className="text-sm text-neutral-500">—</span>}</div>
        </DetailSection>

        <DetailSection title={t.sourceRecords}>
          <ul className="space-y-3">{paper.source_records.map((source) => <li key={source.source} className="flex flex-col justify-between gap-1 border-b border-neutral-200 pb-3 text-sm sm:flex-row"><span className="font-medium text-primary">{source.source}</span><span className="break-all text-neutral-500">{source.external_id || '—'} · {formatDateTime(source.fetched_at, locale)}</span></li>)}</ul>
        </DetailSection>

        <DetailSection title={t.bibtex}>
          {/* Clipboard API 由明确用户点击触发，满足浏览器安全策略且无需额外权限预取。 */}
          <div className="relative rounded-lg bg-neutral-50 p-5 dark:bg-neutral-800"><pre className="overflow-x-auto whitespace-pre-wrap pr-8 font-mono text-xs leading-6 text-neutral-600 dark:text-neutral-500">{paper.bibtex}</pre><button type="button" onClick={() => navigator.clipboard.writeText(paper.bibtex)} className="absolute right-3 top-3 rounded-md p-2 text-neutral-500 hover:bg-background hover:text-accent" aria-label={t.copy}><ClipboardDocumentIcon className="h-4 w-4" /></button></div>
        </DetailSection>

        <DetailSection title={t.classification}>
          <div className="flex flex-wrap gap-2">{paper.relevance_reasons.length ? paper.relevance_reasons.map((reason) => <span key={reason} className="tag">{reason}</span>) : <span className="text-sm text-neutral-500">—</span>}</div>
        </DetailSection>

        <DetailSection title={t.networkAssessment}>
          <dl className="grid gap-x-8 gap-y-4 sm:grid-cols-2">
            <Meta label={t.networkMethod} value={(paper.method_tags || []).length ? paper.method_tags.map((tag) => networkMethodLabel(tag, locale)).join(', ') : '—'} />
            <Meta label={t.assessmentStatus} value={paper.method_tag_status || '—'} />
            <Meta label={t.confidence} value={typeof paper.method_tag_confidence === 'number' ? `${Math.round(paper.method_tag_confidence * 100)}%` : '—'} />
            <Meta label={t.assessmentSource} value={[paper.method_tag_source, paper.method_tag_model].filter(Boolean).join(' · ') || '—'} />
          </dl>
          <div className="mt-4 flex flex-wrap gap-2">{(paper.method_tag_reasons || []).map((reason) => <span key={reason} className="tag">{reason}</span>)}</div>
        </DetailSection>
      </article>
    </main>
  );
}

/** 详情区块统一标题层级和纵向节奏，保证新增元数据时不会复制整套样式。 */
function DetailSection({ title, children }: { title: string; children: React.ReactNode }) {
  return <section className="mt-12 border-t border-neutral-200 pt-7"><h2 className="font-serif text-2xl font-semibold text-primary">{title}</h2><div className="mt-4 text-sm leading-7 text-neutral-600 dark:text-neutral-500">{children}</div></section>;
}

/** `<dt>/<dd>` 保留字段名与值的语义关联，窄屏时再由父级网格自然降为单列。 */
function Meta({ label, value }: { label: string; value: string }) {
  return <div><dt className="text-xs font-medium text-neutral-500">{label}</dt><dd className="tabular mt-1 break-words text-sm text-primary">{value}</dd></div>;
}

/** 与真实详情宽度一致的占位骨架，用于抑制请求阶段的布局跳动。 */
function DetailSkeleton() {
  return <main id="main-content" className="mx-auto max-w-4xl px-4 py-20"><div className="skeleton h-5 w-28" /><div className="skeleton mt-10 h-12 w-4/5" /><div className="skeleton mt-5 h-5 w-1/2" /><div className="skeleton mt-14 h-40 w-full" /></main>;
}

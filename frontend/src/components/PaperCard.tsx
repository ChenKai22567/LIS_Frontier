'use client';

/**
 * 首页文献卡片。
 *
 * 标题与标签保持个人博客论文卡片层级；摘要只呈现当前语言的一份文本，来源、BibTeX
 * 与网络方法标签则作为次级操作放在底部，避免主阅读路径被元数据打断。
 */

import { useState } from 'react';
import { FavoriteButton } from '@/components/ReaderProvider';
import Link from 'next/link';
import { AnimatePresence, motion } from 'framer-motion';
import {
  ArrowTopRightOnSquareIcon,
  BookOpenIcon,
  CircleStackIcon,
  ClipboardDocumentCheckIcon,
  ClipboardDocumentIcon,
} from '@heroicons/react/24/outline';
import { useApp } from '@/components/AppProviders';
import { ExpandableAbstract } from '@/components/ExpandableAbstract';
import { formatCount, formatDate, networkMethodLabel, poolLabel, scuSocialTierLabel, tierLabel } from '@/lib/labels';
import type { Paper } from '@/types/api';

export function PaperCard({ paper, onSaved }: { paper: Paper; onSaved: (saved: boolean) => void }) {
  /** BibTeX 是唯一保留的卡片内扩展面板；摘要由行内组件独立管理。 */
  const { locale, t } = useApp();
  const [bibtexExpanded, setBibtexExpanded] = useState(false);
  const [copied, setCopied] = useState(false);
  const translatedTitle = locale === 'zh' ? paper.title_zh : '';
  const primaryTitle = translatedTitle || paper.title;
  const secondaryTitle = translatedTitle ? paper.title : '';
  const abstract = locale === 'zh' ? (paper.abstract_zh || paper.abstract) : paper.abstract;
  const jcrSummary = paper.jcr_quartiles?.join('·');
  const scuTier = paper.scu_social_tier ? scuSocialTierLabel(paper.scu_social_tier, locale) : '';
  const hasRanks = Boolean(jcrSummary || scuTier);
  const publicationMeta = (
    <span className="whitespace-nowrap">
      <span className="mr-2 text-neutral-400">·</span>
      <time className="tabular text-neutral-500" dateTime={paper.publication_date || undefined}>
        {formatDate(paper.publication_date, locale)}
      </time>
    </span>
  );
  const citationMeta = paper.citation_count > 0 ? (
    <span className="whitespace-nowrap">
      <span className="mr-2 text-neutral-400">·</span>
      <span className="tabular text-neutral-500">{t.citations} {formatCount(paper.citation_count)}</span>
    </span>
  ) : null;
  const trailingMeta = citationMeta ?? publicationMeta;

  const copyBibtex = async () => {
    // 复制状态短暂保留，既反馈成功又避免永久占用按钮语义。
    await navigator.clipboard.writeText(paper.bibtex);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1600);
  };

  return (
    <article className="paper-card p-5 sm:p-6">
      <div className="flex flex-col items-start justify-between gap-2 sm:flex-row sm:gap-4">
        <div className="min-w-0">
          <Link href={`/paper?id=${encodeURIComponent(paper.id)}`} className="group/title">
            <h2 className="text-balance text-lg font-semibold leading-snug tracking-[-0.015em] text-primary transition-colors group-hover/title:text-accent sm:text-xl">
              {primaryTitle}
            </h2>
          </Link>
          {secondaryTitle && <p className="mt-1.5 text-sm leading-relaxed text-neutral-500">{secondaryTitle}</p>}
        </div>
        <div className="flex w-full shrink-0 flex-wrap items-center justify-start gap-2 pt-0.5 sm:w-auto sm:justify-end">
          <span className="tag !text-accent">{tierLabel(paper.tier, locale)}</span>
          <span className="tag">{poolLabel(paper.pool, locale)}</span>
          <time className="tabular text-sm font-medium text-neutral-500" dateTime={paper.publication_date || undefined}>
            {paper.year || '—'}
          </time>
        </div>
      </div>

      <p className="mt-2 text-sm leading-relaxed text-neutral-600 dark:text-neutral-500">
        {paper.authors.length ? paper.authors.join(', ') : '—'}
      </p>
      <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm leading-5 sm:flex-nowrap sm:items-start sm:gap-x-3">
        <div className="contents sm:flex sm:min-w-0 sm:flex-wrap sm:items-baseline sm:gap-x-2 sm:gap-y-1">
          <span className="min-w-0 break-words font-medium text-accent">{paper.journal_name}</span>
          {citationMeta && publicationMeta}
          <span className={hasRanks ? 'hidden sm:contents' : 'contents'}>{trailingMeta}</span>
        </div>
        {hasRanks && (
          <div className="flex max-w-full flex-wrap items-center gap-x-2 gap-y-1 sm:ml-auto sm:min-h-5 sm:shrink-0">
            <span className="contents sm:hidden">{trailingMeta}</span>
            <div className="flex shrink-0 items-center gap-1.5">
              {jcrSummary && (
                <span className="tag paper-rank-tag">
                  <span>JCR</span>{' '}
                  <span className="font-semibold text-accent">{jcrSummary}</span>
                </span>
              )}
              {scuTier && (
                <span className="tag paper-rank-tag" title={`${t.scuSocialShort} ${scuTier}`}>
                  <span className="sm:hidden">{locale === 'zh' ? '川大' : 'SCU'}</span>
                  <span className="hidden sm:inline">{t.scuSocialShort}</span>{' '}
                  <span className="font-semibold text-accent">
                    <span className="sm:hidden">{locale === 'zh' ? `${paper.scu_social_tier}类` : scuTier}</span>
                    <span className="hidden sm:inline">{scuTier}</span>
                  </span>
                </span>
              )}
            </div>
          </div>
        )}
      </div>

      {abstract && (
        <ExpandableAbstract
          key={`${paper.id}:${locale}`}
          text={abstract}
          expandLabel={t.expandAbstract}
          collapseLabel={t.collapseAbstract}
        />
      )}

      {paper.keywords.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-2">
          {paper.keywords.slice(0, 3).map((keyword) => <span key={keyword} className="tag">{keyword}</span>)}
        </div>
      )}

      <div className="paper-actions mt-4 flex flex-wrap gap-2">
        {paper.canonical_url && (
          <a href={paper.canonical_url} target="_blank" rel="noreferrer" className="action-button">
            <ArrowTopRightOnSquareIcon />{t.original}
          </a>
        )}
        {paper.bibtex && (
          <button type="button" onClick={() => setBibtexExpanded((value) => !value)} className="action-button" aria-expanded={bibtexExpanded}>
            <BookOpenIcon />{t.bibtex}
          </button>
        )}
        <Link href={`/paper?id=${encodeURIComponent(paper.id)}`} className="action-button">
          <CircleStackIcon />{t.details}
        </Link>
        <FavoriteButton id={paper.id} saved={paper.is_favorite} onSaved={onSaved} />
        {(paper.method_tags || []).map((tag) => <span key={tag} className="action-tag">{networkMethodLabel(tag, locale)}</span>)}
      </div>

      <AnimatePresence initial={false}>
        {bibtexExpanded && (
          <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
            <div className="relative mt-4 rounded-lg border border-neutral-200 bg-neutral-50 p-4 dark:bg-neutral-800">
              <pre className="overflow-x-auto whitespace-pre-wrap pr-10 font-mono text-xs leading-6 text-neutral-600 dark:text-neutral-500">{paper.bibtex}</pre>
              <button type="button" onClick={copyBibtex} className="absolute right-2 top-2 rounded-md p-2 text-neutral-500 transition-colors hover:bg-background hover:text-accent" aria-label={t.copy}>
                {copied ? <ClipboardDocumentCheckIcon className="h-4 w-4" /> : <ClipboardDocumentIcon className="h-4 w-4" />}
              </button>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </article>
  );
}

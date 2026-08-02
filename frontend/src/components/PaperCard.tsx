'use client';

import { useState } from 'react';
import Link from 'next/link';
import { AnimatePresence, motion } from 'framer-motion';
import {
  ArrowTopRightOnSquareIcon,
  BookOpenIcon,
  CircleStackIcon,
  ClipboardDocumentCheckIcon,
  ClipboardDocumentIcon,
  DocumentTextIcon,
} from '@heroicons/react/24/outline';
import { useApp } from '@/components/AppProviders';
import { formatDate, networkMethodLabel, poolLabel, tierLabel } from '@/lib/labels';
import type { Paper } from '@/types/api';

export function PaperCard({ paper }: { paper: Paper }) {
  const { locale, t } = useApp();
  const [expanded, setExpanded] = useState<'abstract' | 'bibtex' | null>(null);
  const [copied, setCopied] = useState(false);
  const translatedTitle = locale === 'zh' ? paper.title_zh : '';
  const primaryTitle = translatedTitle || paper.title;
  const secondaryTitle = translatedTitle ? paper.title : '';
  const abstract = locale === 'zh' ? (paper.abstract_zh || paper.abstract) : paper.abstract;

  const copyBibtex = async () => {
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
      <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
        <span className="font-medium text-accent">{paper.journal_name}</span>
        <span className="text-neutral-400">·</span>
        <span className="tabular text-neutral-500">{formatDate(paper.publication_date, locale)}</span>
        {paper.citation_count > 0 && (
          <><span className="text-neutral-400">·</span><span className="tabular text-neutral-500">{t.citations} {paper.citation_count}</span></>
        )}
      </div>

      {abstract && <p className="mt-3 line-clamp-3 text-sm leading-6 text-neutral-600 dark:text-neutral-500">{abstract}</p>}

      {paper.keywords.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-2">
          {paper.keywords.slice(0, 3).map((keyword) => <span key={keyword} className="tag">{keyword}</span>)}
        </div>
      )}

      <div className="mt-4 flex flex-wrap gap-2">
        {paper.canonical_url && (
          <a href={paper.canonical_url} target="_blank" rel="noreferrer" className="action-button">
            <ArrowTopRightOnSquareIcon className="h-3.5 w-3.5" />{t.original}
          </a>
        )}
        {(paper.abstract || paper.abstract_zh) && (
          <button type="button" onClick={() => setExpanded(expanded === 'abstract' ? null : 'abstract')} className="action-button" aria-expanded={expanded === 'abstract'}>
            <DocumentTextIcon className="h-3.5 w-3.5" />{t.abstract}
          </button>
        )}
        {paper.bibtex && (
          <button type="button" onClick={() => setExpanded(expanded === 'bibtex' ? null : 'bibtex')} className="action-button" aria-expanded={expanded === 'bibtex'}>
            <BookOpenIcon className="h-3.5 w-3.5" />{t.bibtex}
          </button>
        )}
        <Link href={`/paper?id=${encodeURIComponent(paper.id)}`} className="action-button">
          <CircleStackIcon className="h-3.5 w-3.5" />{t.details}
        </Link>
        {(paper.method_tags || []).map((tag) => <span key={tag} className="action-tag">{networkMethodLabel(tag, locale)}</span>)}
      </div>

      <AnimatePresence initial={false}>
        {expanded === 'abstract' && (
          <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
            <div className="mt-4 rounded-lg border border-neutral-200 bg-neutral-50 p-4 text-sm leading-7 text-neutral-600 dark:bg-neutral-800 dark:text-neutral-500">
              {abstract || t.noAbstract}
              {locale === 'zh' && paper.abstract_zh && paper.abstract && <p className="mt-4 border-t border-neutral-200 pt-4">{paper.abstract}</p>}
            </div>
          </motion.div>
        )}
        {expanded === 'bibtex' && (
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

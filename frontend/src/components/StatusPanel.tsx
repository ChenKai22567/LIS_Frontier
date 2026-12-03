'use client';

import { CheckCircleIcon, ClockIcon, ExclamationTriangleIcon } from '@heroicons/react/24/outline';
import { useApp } from '@/components/AppProviders';
import { formatCount, formatDateTime } from '@/lib/labels';
import type { IngestionRun, Stats } from '@/types/api';

/**
 * 将数据库累计统计与最近一次采集批次并列展示：前者回答“现在有多少”，后者回答“这次运行如何”。
 * run 的 undefined 表示尚在请求、null 表示没有可用批次，二者不可合并，否则会把加载态误报为无记录。
 */
export function StatusPanel({ run, stats }: { run: IngestionRun | null | undefined; stats: Stats | null }) {
  const { locale, t } = useApp();
  const summary = [
    { label: t.papers, value: stats ? formatCount(stats.papers) : undefined },
    { label: t.journals, value: stats ? formatCount(stats.journals) : undefined },
    { label: t.corePapers, value: stats ? formatCount(stats.core) : undefined },
    { label: t.updated, value: stats ? formatDateTime(stats.last_updated_at, locale) : undefined, icon: <ClockIcon className="h-4 w-4" /> },
  ];
  return (
    <section id="status" className="scroll-mt-24 border-t border-neutral-200 pt-10">
      <div className="flex items-center gap-3">
        <h2 className="font-serif text-2xl font-semibold text-primary">{t.runStatus}</h2>
        {run && (run.status === 'success' ? <CheckCircleIcon className="h-5 w-5 text-emerald-600" /> : <ExclamationTriangleIcon className="h-5 w-5 text-amber-600" />)}
      </div>
      <div className="mt-5 grid grid-cols-2 gap-x-4 sm:block">
        <div className="min-w-0 border-l-2 border-accent pl-4 sm:pl-5">
          <h3 className="text-xs font-semibold text-primary">{t.updateStats}</h3>
          <div className="mt-4 grid gap-x-8 gap-y-5 sm:grid-cols-2 lg:grid-cols-4">
            {summary.map((item) => <StatusItem key={item.label} label={item.label} value={item.value} icon={item.icon} />)}
          </div>
        </div>
        <div className="min-w-0 border-l-2 border-neutral-200 pl-4 sm:mt-6 sm:pl-5">
          <h3 className="text-xs font-semibold text-primary">{t.successReport}</h3>
          {!run ? <p className="mt-4 text-sm text-neutral-500">{t.noRun}</p> : (
            <div className="mt-4 grid gap-x-8 gap-y-5 sm:grid-cols-2 lg:grid-cols-4">
              <StatusItem label={t.successfulJournals} value={`${formatCount(run.journals_succeeded)}/${formatCount(run.journals_total)}`} />
              <StatusItem label={t.failedJournals} value={formatCount(run.journals_failed)} />
              <StatusItem label={t.added} value={formatCount(run.inserted)} />
              <StatusItem label={t.rateLimited} value={formatCount(run.rate_limited)} />
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

/** 小型状态项统一数字字体和骨架占位，避免四项异步就绪时产生不一致的高度跳动。 */
function StatusItem({ label, value, icon }: { label: string; value?: string; icon?: React.ReactNode }) {
  return <div className="min-w-0"><p className="flex items-center gap-1.5 text-xs text-neutral-500">{icon}{label}</p><p className="tabular mt-1 break-words text-sm font-semibold text-primary sm:text-base">{value === undefined ? <span className="skeleton inline-block h-5 w-14" /> : value}</p></div>;
}

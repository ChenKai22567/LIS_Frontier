'use client';

import { AnimatePresence, motion } from 'framer-motion';
import { AdjustmentsHorizontalIcon, XMarkIcon } from '@heroicons/react/24/outline';
import { useApp } from '@/components/AppProviders';
import { useReader } from '@/components/ReaderProvider';
import { StyledDatePicker } from '@/components/StyledDatePicker';
import { StyledMultiSelect, type StyledMultiSelectOption } from '@/components/StyledMultiSelect';
import { StyledSelect, type StyledSelectOption } from '@/components/StyledSelect';
import { isoLocal } from '@/lib/dateRanges';
import { formatCount, networkMethodLabel, poolLabel, scuSocialTierLabel, tierLabel } from '@/lib/labels';
import type { PaperListResponse, PaperQuery } from '@/types/api';

interface Props {
  /** 展开状态由父组件持有，便于“清除筛选”同时收起面板。 */
  open: boolean;
  setOpen: (value: boolean) => void;
  query: PaperQuery;
  update: (patch: Partial<PaperQuery>) => void;
  facets: PaperListResponse['facets'];
  clear: () => void;
}

/**
 * 高级筛选把 API facet 转为统一的美化选择器选项，并只回传 PaperQuery 补丁。
 * 组件不直接请求数据，避免筛选面板与列表产生两套竞态和错误状态。
 */
export function FilterPanel({ open, setOpen, query, update, facets, clear }: Props) {
  const { email } = useReader();
  const { locale, t } = useApp();
  // 搜索词不计入徽标：徽标只提示折叠面板内部仍有多少项条件生效。
  const active = ['date_from', 'date_to', 'journal', 'pool', 'jcr_quartile', 'scu_social_tier', 'tier', 'paper_type', 'source', 'network_method', 'has_abstract', 'has_translation', 'favorites_only']
    .filter((key) => Boolean(query[key as keyof PaperQuery])).length;

  // 单选控件显式插入“全部”，用空字符串与 API 的“无此过滤条件”协议对齐。
  const withAll = (items: StyledSelectOption[]): StyledSelectOption[] => [
    { value: '', label: t.all },
    ...items,
  ];
  const facetOptions = (items: Array<{ value: string; count: number }>, label = (value: string) => value) =>
    withAll(items.map((item) => ({ value: item.value, label: label(item.value), meta: formatCount(item.count) })));
  const booleanOptions = withAll([
    { value: 'true', label: t.yes },
    { value: 'false', label: t.no },
  ]);
  // 多选值以逗号存入 URL；统一清理空白可避免手工编辑查询串产生幽灵选项。
  const splitValues = (value: string) => value.split(',').map((item) => item.trim()).filter(Boolean);
  const selectedPools = splitValues(query.pool);
  const selectedJournals = splitValues(query.journal);
  const selectedTiers = splitValues(query.tier);
  const selectedMethods = splitValues(query.network_method);
  const selectedLabel = (count: number) => t.selectedCount.replace('{count}', String(count));
  // facet 的 count 和 group 都保留下来：前者帮助判断结果规模，后者用于说明期刊归属的期刊池。
  const multiOptions = (
    items: Array<{ value: string; count: number; group?: string }>,
    label = (value: string) => value,
    description?: (group: string) => string,
  ): StyledMultiSelectOption[] => items.map((item) => ({
    value: item.value,
    label: label(item.value),
    meta: formatCount(item.count),
    description: item.group && description ? description(item.group) : undefined,
  }));
  // 期刊所关联的池只用于半选提示，不写入 query.pool；因此选择期刊本身不会反向裁剪候选期刊。
  const linkedPools = [...new Set(facets.journals
    .filter((item) => selectedJournals.includes(item.value) && item.group)
    .map((item) => item.group as string))];
  // 只有用户主动勾选的期刊池才缩小候选列表；已选期刊始终保留，以支持跨池并集组合。
  const journalFacets = facets.journals.filter((item) => (
    selectedJournals.includes(item.value)
    || selectedPools.length === 0
    || Boolean(item.group && selectedPools.includes(item.group))
  ));
  // 不依赖后端 facet 返回顺序，固定按照业务相关性从 core 到 other 展示。
  const tierOrder = new Map([['core', 0], ['proxy', 1], ['eco', 2], ['other', 3]]);
  const tierFacets = [...facets.tiers].sort((left, right) => (
    (tierOrder.get(left.value) ?? 99) - (tierOrder.get(right.value) ?? 99)
  ));
  const updateMulti = (field: 'journal' | 'pool' | 'jcr_quartile' | 'scu_social_tier' | 'tier' | 'network_method', values: string[]) => {
    update({ [field]: values.join(',') });
  };
  // 期刊变化只更新 journal。所属池由 linkedPools 实时派生，避免把关联提示误当成显式池过滤。
  const updateJournals = (values: string[]) => {
    update({ journal: values.join(',') });
  };
  // 上限使用浏览器本地“今天”，与首页快捷日期范围保持同一时区语义。
  const today = isoLocal(new Date());
  return (
    <>
      <button type="button" onClick={() => setOpen(!open)} className={`inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border px-4 text-sm font-medium transition-all ${open || active ? 'border-accent bg-accent text-white' : 'border-neutral-200 bg-background text-neutral-600 hover:border-accent hover:text-accent'}`} aria-expanded={open}>
        <AdjustmentsHorizontalIcon className="h-4 w-4" />{t.filter}{active > 0 && <span className="tabular rounded bg-white/20 px-1.5 py-0.5 text-[11px]">{active}</span>}
      </button>
      <AnimatePresence initial={false}>
        {/* height:auto 动画使筛选项可响应式换行，而无需维护易失真的固定面板高度。 */}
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
                  <StyledMultiSelect values={selectedPools} indeterminateValues={linkedPools} onChange={(values) => updateMulti('pool', values)} options={multiOptions(facets.pools, (value) => poolLabel(value, locale))} ariaLabel={t.pool} allLabel={t.all} selectedLabel={selectedLabel} doneLabel={t.done} emptyLabel={t.noOptions} />
                </div>
                <div className="col-span-full min-w-0 text-xs font-medium text-neutral-600 sm:col-span-1">
                  <span className="flex items-center justify-between gap-2"><span>{t.journal}</span><span className="truncate text-[10px] font-normal text-accent">{t.journalPoolLinked}</span></span>
                  <StyledMultiSelect values={selectedJournals} onChange={updateJournals} options={multiOptions(journalFacets, (value) => value, (group) => poolLabel(group, locale))} ariaLabel={t.journal} allLabel={t.all} selectedLabel={selectedLabel} doneLabel={t.done} searchable searchPlaceholder={t.searchOptions} emptyLabel={t.noOptions} />
                </div>
                <div className="col-span-full grid grid-cols-2 gap-3 sm:contents">
                  <div className="col-span-2 min-w-0 text-xs font-medium text-neutral-600 min-[400px]:col-span-1">
                    {t.jcrQuartile}
                    <StyledMultiSelect values={splitValues(query.jcr_quartile)} onChange={(values) => updateMulti('jcr_quartile', values)} options={multiOptions(facets.jcr_quartiles ?? [])} ariaLabel={t.jcrQuartile} allLabel={t.all} selectedLabel={selectedLabel} doneLabel={t.done} emptyLabel={t.noOptions} />
                  </div>
                  <div className="col-span-2 min-w-0 text-xs font-medium text-neutral-600 min-[400px]:col-span-1">
                    {t.scuSocialTier}
                    <StyledMultiSelect values={splitValues(query.scu_social_tier)} onChange={(values) => updateMulti('scu_social_tier', values)} options={multiOptions(facets.scu_social_tiers ?? [], (value) => scuSocialTierLabel(value, locale))} ariaLabel={t.scuSocialTier} allLabel={t.all} selectedLabel={selectedLabel} doneLabel={t.done} emptyLabel={t.noOptions} />
                  </div>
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
              <div className="mt-4 flex items-center justify-end gap-4">
                {email && <label className="mr-auto inline-flex min-h-8 cursor-pointer items-center gap-2 text-sm text-primary">
                  <input type="checkbox" className="h-4 w-4 accent-[var(--accent)]" checked={query.favorites_only === 'true'}
                    onChange={event => update({ favorites_only: event.target.checked ? 'true' : '' })} />
                  {t.favoritesOnly}
                </label>}
                {/* 清空后主动收起，明确反馈高级条件已经全部退出。 */}
                <button type="button" onClick={() => { clear(); setOpen(false); }} className="inline-flex items-center gap-1.5 text-xs font-medium text-neutral-500 transition-colors hover:text-accent"><XMarkIcon className="h-3.5 w-3.5" />{t.clear}</button>
              </div>
            </div>
          </motion.section>
        )}
      </AnimatePresence>
    </>
  );
}

import type { Locale } from '@/lib/i18n';
import type { JcrVersion } from '@/types/api';

/** 站点自动任务使用的业务时区；显示不随访问者设备时区漂移。 */
const SITE_TIME_ZONE = 'Asia/Shanghai';
const countFormatter = new Intl.NumberFormat('en-US');

// 后端只传稳定代码，所有面向读者的标签在这里集中双语化。
const poolLabels: Record<string, [string, string]> = {
  'patent-tech-mining': ['专利技术挖掘', 'Patent & technology mining'],
  'bibliometrics-evaluation': ['文献计量与评价', 'Bibliometrics & evaluation'],
  'science-policy-innovation': ['科技政策与创新', 'Science policy & innovation'],
  'info-methods-datamining': ['信息方法与数据挖掘', 'Information methods & data mining'],
  'ai-usage-behavior': ['AI 使用行为', 'AI use & behavior'],
  'complex-network-analysis': ['复杂网络分析', 'Complex network analysis'],
  'knowledge-graph-semantic': ['知识图谱与语义', 'Knowledge graph & semantics'],
  'comprehensive-high-impact': ['综合高影响力', 'High-impact multidisciplinary'],
};

const tierLabels: Record<string, [string, string]> = {
  core: ['核心', 'Core'],
  proxy: ['邻近', 'Adjacent'],
  eco: ['背景', 'Context'],
  other: ['其他', 'Other'],
};

const networkMethodLabels: Record<string, [string, string]> = {
  'social-network-analysis': ['社会网络分析', 'Social network analysis'],
  'complex-network-analysis': ['复杂网络分析', 'Complex network analysis'],
};

export function poolLabel(value: string, locale: Locale): string {
  /** 将期刊池代码转换为当前界面的可读名称。 */
  return poolLabels[value]?.[locale === 'zh' ? 0 : 1] || value;
}

export function tierLabel(value: string, locale: Locale): string {
  /** 将相关性等级转换为中文或英文短标签。 */
  return tierLabels[value]?.[locale === 'zh' ? 0 : 1] || value;
}

export function networkMethodLabel(value: string, locale: Locale): string {
  /** 将受控网络方法代码转换为不可交互的展示标签。 */
  return networkMethodLabels[value]?.[locale === 'zh' ? 0 : 1] || value;
}

export function formatCount(value: number): string {
  return countFormatter.format(value);
}

export function scuSocialTierLabel(value: string, locale: Locale): string {
  return locale === 'zh' ? `${value} 类` : `Tier ${value}`;
}

export function jcrVersionLabel(version: JcrVersion, locale: Locale): string {
  const { data_year: dataYear, edition_year: editionYear, release_month: releaseMonth } = version;
  if (locale === 'zh') return `JCR ${editionYear} 版 · ${dataYear} 年数据 · ${releaseMonth} 月快照`;
  const month = new Intl.DateTimeFormat('en-US', { month: 'long', timeZone: 'UTC' })
    .format(new Date(Date.UTC(editionYear, releaseMonth - 1, 1)));
  return `JCR ${editionYear} edition · ${dataYear} data · ${month} snapshot`;
}

export function formatDate(value: string | null, locale: Locale): string {
  /** 发表日期是纯日历日期，固定按 UTC 格式化可避免跨时区后退一天。 */
  if (!value) return '—';
  return new Intl.DateTimeFormat(locale === 'zh' ? 'zh-CN' : 'en-US', {
    year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC',
  }).format(new Date(`${value}T00:00:00Z`));
}

export function formatDateTime(value: string | null, locale: Locale): string {
  /** 将 API 的 UTC 时间稳定显示为每日任务所使用的北京时间。 */
  if (!value) return '—';
  return new Intl.DateTimeFormat(locale === 'zh' ? 'zh-CN' : 'en-US', {
    year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
    timeZone: SITE_TIME_ZONE,
  }).format(new Date(value));
}

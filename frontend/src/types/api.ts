/** 相关性等级是配置规则的稳定机器值；显示名称在 labels.ts 中按语言映射。 */
export type Tier = 'core' | 'proxy' | 'eco' | 'other';
export type JcrQuartile = 'Q1' | 'Q2' | 'Q3' | 'Q4';
export type ScuSocialTier = 'A' | 'B' | 'C';

export interface JcrVersion {
  data_year: number;
  edition_year: number;
  release_month: number;
}

/**
 * 列表与详情共享的规范化文献模型。字符串字段由后端保证至少为空字符串，
 * 只有确实未知且需要与“空内容”区分的标识符或日期使用 null。
 */
export interface Paper {
  is_favorite: boolean;
  /** 站内稳定 UUID，不依赖 DOI 是否存在。 */
  id: string;
  /** DOI 已规范化；无 DOI 文献由后端指纹去重。 */
  doi: string | null;
  title: string;
  title_zh: string;
  abstract: string;
  abstract_zh: string;
  authors: string[];
  journal_name: string;
  jcr_quartiles?: JcrQuartile[];
  scu_social_tier?: ScuSocialTier | null;
  publication_date: string | null;
  year: number | null;
  paper_type: string;
  canonical_url: string;
  pool: string;
  tier: Tier;
  relevance_reasons: string[];
  /** 可包含社会网络分析、复杂网络分析等受控方法标签。 */
  method_tags: string[];
  method_tag_status: string;
  method_tag_confidence: number;
  method_tag_reasons: string[];
  method_tag_source: string;
  method_tag_model: string;
  keywords: string[];
  citation_count: number;
  primary_source: string;
  abstract_source: string;
  source_names: string[];
  /** 首次发现与最后合并时间均为后端 ISO 时间戳。 */
  discovered_at: string;
  updated_at: string;
  bibtex: string;
}

/** 详情接口在列表字段之上补充外部标识及逐来源抓取记录。 */
export interface PaperDetail extends Paper {
  jcr_ranks?: Array<{ category: string; quartile: JcrQuartile }>;
  jcr_version?: JcrVersion | null;
  openalex_id: string;
  semantic_scholar_id: string;
  source_records: Array<{ source: string; external_id: string; fetched_at: string }>;
}

/** group 主要用于表达“期刊属于哪个期刊池”，其他 facet 可以省略。 */
export interface FacetOption { value: string; count: number; group?: string }

/** 分页列表响应同时携带基于完整结果集计算的筛选面，避免前端从当前页推断全局选项。 */
export interface PaperListResponse {
  items: Paper[];
  total: number;
  page: number;
  page_size: number;
  facets: {
    journals: FacetOption[];
    pools: FacetOption[];
    jcr_quartiles?: FacetOption[];
    scu_social_tiers?: FacetOption[];
    years: FacetOption[];
    tiers: FacetOption[];
    types: FacetOption[];
    sources: FacetOption[];
    network_methods: FacetOption[];
  };
  last_updated_at: string | null;
}

/** 首页采集状态使用的全库聚合统计。 */
export interface Stats {
  papers: number;
  journals: number;
  core: number;
  proxy: number;
  eco: number;
  other: number;
  last_updated_at: string | null;
}

/** 最近一次自动采集批次的审计摘要，用于定位失败期刊、限流和截断。 */
export interface IngestionRun {
  id: string;
  started_at: string;
  finished_at: string | null;
  status: string;
  /** scheduled/bootstrap/legacy；API 已排除人工回溯批次。 */
  run_kind: string;
  from_date: string;
  to_date: string;
  journals_total: number;
  journals_succeeded: number;
  journals_failed: number;
  fetched: number;
  inserted: number;
  updated: number;
  duplicates: number;
  requeued_for_enrichment: number;
  rate_limited: number;
  truncated: boolean;
  errors: Array<Record<string, unknown>>;
}

/**
 * 列表 API 的可序列化查询状态。多选项使用逗号分隔字符串，
 * 这样浏览器地址栏可直接保存、复制并在刷新后无损恢复。
 */
export interface PaperQuery {
  favorites_only: '' | 'true';
  q: string;
  date_from: string;
  date_to: string;
  journal: string;
  pool: string;
  jcr_quartile: string;
  scu_social_tier: string;
  tier: string;
  paper_type: string;
  source: string;
  network_method: string;
  has_abstract: string;
  has_translation: string;
  sort: string;
  page: number;
  page_size: number;
}

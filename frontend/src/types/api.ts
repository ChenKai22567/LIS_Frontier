export type Tier = 'core' | 'proxy' | 'eco' | 'other';

export interface Paper {
  id: string;
  doi: string | null;
  title: string;
  title_zh: string;
  abstract: string;
  abstract_zh: string;
  authors: string[];
  journal_name: string;
  publication_date: string | null;
  year: number | null;
  paper_type: string;
  canonical_url: string;
  pool: string;
  tier: Tier;
  relevance_reasons: string[];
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
  discovered_at: string;
  updated_at: string;
  bibtex: string;
}

export interface PaperDetail extends Paper {
  openalex_id: string;
  semantic_scholar_id: string;
  source_records: Array<{ source: string; external_id: string; fetched_at: string }>;
}

export interface FacetOption { value: string; count: number; group?: string }

export interface PaperListResponse {
  items: Paper[];
  total: number;
  page: number;
  page_size: number;
  facets: {
    journals: FacetOption[];
    pools: FacetOption[];
    years: FacetOption[];
    tiers: FacetOption[];
    types: FacetOption[];
    sources: FacetOption[];
    network_methods: FacetOption[];
  };
  last_updated_at: string | null;
}

export interface Stats {
  papers: number;
  journals: number;
  core: number;
  proxy: number;
  eco: number;
  other: number;
  last_updated_at: string | null;
}

export interface IngestionRun {
  id: string;
  started_at: string;
  finished_at: string | null;
  status: string;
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

export interface PaperQuery {
  q: string;
  date_from: string;
  date_to: string;
  journal: string;
  pool: string;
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

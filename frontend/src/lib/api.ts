import type { IngestionRun, PaperDetail, PaperListResponse, PaperQuery, Stats } from '@/types/api';

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || '/api/v1';

async function request<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { Accept: 'application/json' },
    signal,
    cache: 'no-store',
  });
  if (!response.ok) {
    throw new Error(response.status === 401 ? 'unauthorized' : `request_failed_${response.status}`);
  }
  return response.json() as Promise<T>;
}

export function fetchPapers(query: PaperQuery, signal?: AbortSignal): Promise<PaperListResponse> {
  const params = new URLSearchParams();
  Object.entries(query).forEach(([key, value]) => {
    if (value !== '' && value !== null && value !== undefined) params.set(key, String(value));
  });
  return request<PaperListResponse>(`/papers?${params.toString()}`, signal);
}

export function fetchPaper(id: string, signal?: AbortSignal): Promise<PaperDetail> {
  return request<PaperDetail>(`/papers/${encodeURIComponent(id)}`, signal);
}

export function fetchStats(signal?: AbortSignal): Promise<Stats> {
  return request<Stats>('/stats', signal);
}

export function fetchLatestRun(signal?: AbortSignal): Promise<IngestionRun | null> {
  return request<IngestionRun | null>('/runs/latest', signal);
}

import type { IngestionRun, PaperDetail, PaperListResponse, PaperQuery, Stats } from '@/types/api';

// 默认使用同源 `/api/v1`，部署时无需向浏览器暴露服务器地址；环境变量仅用于本地分离调试。
const configuredApiBase = process.env.NEXT_PUBLIC_API_BASE_URL?.trim();
const localApiPattern = /^https?:\/\/(?:127\.0\.0\.1|localhost|\[::1\])(?::\d+)?(?:\/|$)/i;

/**
 * Next 静态导出会在构建时把 NEXT_PUBLIC_* 固化进浏览器脚本。本地 `.env.local` 若被
 * 误用于生产构建，公网访客就会请求各自电脑的 127.0.0.1。生产模式因此拒绝回环地址，
 * 但开发模式仍允许前后端分端口调试；非本机的显式 API 地址保持可配置。
 */
const API_BASE = process.env.NODE_ENV === 'production' && configuredApiBase && localApiPattern.test(configuredApiBase)
  ? '/api/v1'
  : configuredApiBase || '/api/v1';

/**
 * 所有只读接口共享请求行为：明确 JSON、禁用浏览器缓存，并透传 AbortSignal。
 * 统一抛出稳定错误码，视图层无需解析可能包含内部实现信息的响应正文。
 */
export async function request<T>(path: string, signal?: AbortSignal, method = 'GET', body?: unknown): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    method,
    credentials: 'include',
    headers: body === undefined ? { Accept: 'application/json' } : { Accept: 'application/json', 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
    cache: 'no-store',
  });
  if (!response.ok) {
    // 用户操作使用接口错误码选择本地化提示。
    const detail = (await response.json().catch(() => ({}))).detail;
    throw new Error(typeof detail === 'string' ? detail : `request_failed_${response.status}`);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

/** 将非空查询字段序列化；空字符串代表“不筛选”，因此不应发送给后端。 */
export function fetchPapers(query: PaperQuery, signal?: AbortSignal): Promise<PaperListResponse> {
  const params = new URLSearchParams();
  Object.entries(query).forEach(([key, value]) => {
    if (value !== '' && value !== null && value !== undefined) params.set(key, String(value));
  });
  return request<PaperListResponse>(`/papers?${params.toString()}`, signal);
}

/** encodeURIComponent 防止异常或手工构造的 id 改变 URL 路径结构。 */
export function fetchPaper(id: string, signal?: AbortSignal): Promise<PaperDetail> {
  return request<PaperDetail>(`/papers/${encodeURIComponent(id)}`, signal);
}

/** 获取数据库当前累计规模与最后更新时间。 */
export function fetchStats(signal?: AbortSignal): Promise<Stats> {
  return request<Stats>('/stats', signal);
}

/** 获取最近一次采集批次；数据库尚无批次时 API 合法返回 null。 */
export function fetchLatestRun(signal?: AbortSignal): Promise<IngestionRun | null> {
  return request<IngestionRun | null>('/runs/latest', signal);
}

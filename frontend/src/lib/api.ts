import type { IngestionRun, PaperDetail, PaperListResponse, PaperQuery, Stats } from '@/types/api';

// 默认使用同源 `/api/v1`，部署时无需向浏览器暴露服务器地址；环境变量仅用于本地分离调试。
const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || '/api/v1';

/**
 * 所有只读接口共享请求行为：明确 JSON、禁用浏览器缓存，并透传 AbortSignal。
 * 统一抛出稳定错误码，视图层无需解析可能包含内部实现信息的响应正文。
 */
async function request<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { Accept: 'application/json' },
    signal,
    cache: 'no-store',
  });
  if (!response.ok) {
    // 401 单独标识，方便未来重新启用整站 Basic Auth 时增加登录提示而不改每个调用点。
    throw new Error(response.status === 401 ? 'unauthorized' : `request_failed_${response.status}`);
  }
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

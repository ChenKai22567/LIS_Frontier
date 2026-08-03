/**
 * 将 Date 按浏览器本地时区格式化为 API 使用的 YYYY-MM-DD。
 * 不使用 toISOString，因为 UTC 日期在中国时区午夜附近可能与用户看到的自然日不同。
 */
export function isoLocal(date: Date): string {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

/**
 * 生成包含今天在内的滚动日期窗口，所以起点回退 `days - 1` 天；
 * 例如 1 天范围的起止日期应相同，而不是覆盖今天与昨天两天。
 */
export function dateRange(days: number, now = new Date()): { date_from: string; date_to: string } {
  const end = new Date(now);
  const start = new Date(end);
  start.setDate(start.getDate() - (days - 1));
  return { date_from: isoLocal(start), date_to: isoLocal(end) };
}

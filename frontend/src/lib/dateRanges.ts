export function isoLocal(date: Date): string {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

export function dateRange(days: number, now = new Date()): { date_from: string; date_to: string } {
  const end = new Date(now);
  const start = new Date(end);
  start.setDate(start.getDate() - (days - 1));
  return { date_from: isoLocal(start), date_to: isoLocal(end) };
}

// utils/format.ts — 通用格式化工具（单一来源，避免各视图各自实现导致显示不一致）

/**
 * 将 ISO 时间字符串格式化为「YYYY-MM-DD HH:mm」（无秒）。
 * 空值/非法值返回空字符串，避免渲染出 "Invalid Date" 或 "NaN"。
 */
export function formatDateTime(time?: string | null): string {
  if (!time) return ''
  const d = new Date(time)
  if (Number.isNaN(d.getTime())) return ''
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

// utils/statusMeta.ts — 隐患等级/状态语义元数据（UI 优化批次 4）
// 单一来源：色值引用 tokens.css 中的设计令牌（运行时读取，避免 JS 与 CSS 双份魔数）。
// 用途：列表/详情/看板统一「图标 + 文字 + 语义色」，符合色盲友好要求。

let tokenCache: Record<string, string> = {}

/** 读取设计令牌值（tokens.css 定义），带缓存 */
export function readToken(name: string): string {
  if (!tokenCache[name]) {
    if (typeof document !== 'undefined') {
      tokenCache[name] = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
    }
    tokenCache[name] ||= name
  }
  return tokenCache[name]
}

/** 隐患等级：label 中文名 + color 令牌名 */
export const LEVEL_META: Record<string, { label: string; color: string }> = {
  critical: { label: '重大', color: '--lv-critical' },
  major: { label: '较大', color: '--lv-major' },
  minor: { label: '一般', color: '--lv-minor' },
  slight: { label: '轻微', color: '--lv-slight' },
}

/** 隐患状态：label 中文名 + color 令牌名 */
export const STATUS_META: Record<string, { label: string; color: string }> = {
  pending: { label: '待处理', color: '--st-pending' },
  processing: { label: '处理中', color: '--st-processing' },
  reviewing: { label: '待验收', color: '--st-reviewing' },
  closed: { label: '已闭环', color: '--st-closed' },
  rejected: { label: '已驳回', color: '--st-rejected' },
}

export function levelLabel(v: string): string {
  return LEVEL_META[v]?.label ?? v
}

export function statusLabel(v: string): string {
  return STATUS_META[v]?.label ?? v
}

/**
 * el-tag 自定义语义色：浅色底 + 语义色文字/描边（10% 底 / 40% 边）。
 * 用法：`:style="tagStyle(LEVEL_META[row.level]?.color)"`
 */
export function tagStyle(colorVar?: string) {
  const c = readToken(colorVar || '--color-text-regular')
  return {
    '--el-tag-bg-color': `${c}1a`,
    '--el-tag-border-color': `${c}66`,
    '--el-tag-text-color': c,
  }
}

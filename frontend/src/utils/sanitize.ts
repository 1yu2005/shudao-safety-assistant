// utils/sanitize.ts — 前端输出净化（H4 XSS 防护）
//
// AI 回复经 markdown 渲染后以 v-html 注入，虽然 Vue 默认转义插值文本，
// 但 v-html 会原样插入 HTML。此处对渲染结果做白名单净化：
//   - 移除 <script>、<style>、iframe 等危险标签及其内容
//   - 移除 on* 事件属性
//   - 移除 javascript:/vbscript: 等危险链接协议
// 适用于任何需要 v-html 输出的场景（AI 对话、富文本展示等）。

const DANGEROUS_TAGS = ['script', 'style', 'iframe', 'object', 'embed', 'form', 'link', 'meta']
// 危险链接协议
const DANGEROUS_PROTOCOLS = ['javascript:', 'vbscript:']

export function sanitizeHtml(html: string): string {
  let safe = html

  // 1. 整块移除危险标签及其内容（含大小写变体）
  for (const tag of DANGEROUS_TAGS) {
    const openRe = new RegExp(`<${tag}[^>]*>`, 'gi')
    const closeRe = new RegExp(`</${tag}\\s*>`, 'gi')
    // 先按「开始标签 → 结束标签」区间整体删除（无闭合标签时至少删掉标签本身）
    safe = safe.replace(
      new RegExp(`<${tag}[^>]*>.*?</${tag}\\s*>`, 'gis'),
      '',
    )
    safe = safe.replace(openRe, '').replace(closeRe, '')
  }

  // 2. 移除危险协议链接（src/href 等属性值）
  for (const proto of DANGEROUS_PROTOCOLS) {
    safe = safe.replace(
      new RegExp(`(src|href|background)\\s*=\\s*["']?${proto}[^"'\\s]*["']?`, 'gi'),
      '$1="#"',
    )
  }

  // 3. 移除所有 on* 事件属性
  safe = safe.replace(/\s+on\w+\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)/gi, '')

  // 4. 兜底：移除游离的 <script> 片段（无标签包裹的恶意内容）
  safe = safe.replace(/<\/?script[^>]*>/gi, '')

  return safe
}

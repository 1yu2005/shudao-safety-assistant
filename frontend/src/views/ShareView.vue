<!--
  ShareView.vue — 分享回答公开只读页（阶段三）
  功能：通过分享链接 /share/:token 公开查看单条 AI 回答（无需登录）
  展示：AI 回答正文（Markdown 渲染）+ 引用来源列表 + 分享元信息
  路由：/share/:token（无需鉴权）
-->
<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowLeft, ChatDotRound, Document } from '@element-plus/icons-vue'
import { marked } from 'marked'
import { getShare, type ShareContent } from '@/api/ai'
import { sanitizeHtml } from '@/utils/sanitize'

const route = useRoute()
const router = useRouter()

const loading = ref(false)
const share = ref<ShareContent | null>(null)
const errorMsg = ref('')

// AI 回答正文渲染为 HTML（与对话页一致，先经 sanitizeHtml 白名单净化防 XSS）
function renderMarkdown(content: string): string {
  if (!content) return ''
  const rendered = marked.parse(content, {
    breaks: true,
    gfm: true,
  }) as string
  return sanitizeHtml(rendered)
}

function goBack() {
  if (window.history.length > 1) {
    router.back()
  } else {
    router.push('/')
  }
}

async function loadShare() {
  const token = route.params.token as string
  if (!token) {
    errorMsg.value = '分享链接无效'
    return
  }
  loading.value = true
  errorMsg.value = ''
  try {
    const res = await getShare(token)
    share.value = res.data
  } catch (e: any) {
    errorMsg.value = e.message || '分享内容加载失败'
  } finally {
    loading.value = false
  }
}

onMounted(loadShare)
</script>

<template>
  <div class="share-view">
    <!-- 顶部信息栏 -->
    <div class="share-header">
      <button class="back-btn" @click="goBack">
        <el-icon><ArrowLeft /></el-icon>
        返回
      </button>
      <div class="share-info">
        <div class="share-title">
          <el-icon class="chat-icon"><ChatDotRound /></el-icon>
          <span>分享的回答</span>
        </div>
        <div class="share-meta" v-if="share">
          <span class="meta-text">发布于 {{ new Date(share.created_at).toLocaleString('zh-CN') }}</span>
          <span class="meta-text">浏览 {{ share.view_count }} 次</span>
          <span class="expire-tag">有效期至 {{ new Date(share.expires_at).toLocaleString('zh-CN') }}</span>
        </div>
      </div>
    </div>

    <!-- 正文区 -->
    <div class="share-body">
      <div v-if="loading" class="state-tip">
        <el-icon class="is-loading" :size="28"><Document /></el-icon>
        <span>正在加载分享内容...</span>
      </div>
      <div v-else-if="errorMsg" class="state-tip error">
        <span>{{ errorMsg }}</span>
      </div>
      <div v-else-if="share" class="share-content">
        <!-- AI 回答正文 -->
        <div class="answer" v-html="renderMarkdown(share.content)"></div>

        <!-- 引用来源 -->
        <div v-if="share.sources?.length" class="sources">
          <div class="sources-title">引用来源</div>
          <div v-for="(src, si) in share.sources" :key="si" class="source-item">
            <el-icon class="source-icon"><Document /></el-icon>
            <span class="source-name">{{ src.source || src.file_path || '未知来源' }}</span>
            <span v-if="src.category" class="source-category">{{ src.category }}</span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.share-view {
  display: flex;
  flex-direction: column;
  min-height: 100vh;
  background: #f5f5f5;
}

/* 顶部信息栏 */
.share-header {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 12px 24px;
  background: #ffffff;
  border-bottom: 1px solid #e8e8e8;
}
.back-btn {
  display: flex;
  align-items: center;
  gap: 4px;
  background: transparent;
  border: 1px solid #e8e8e8;
  border-radius: 8px;
  padding: 6px 12px;
  font-size: 13px;
  color: #555;
  cursor: pointer;
  transition: all 0.2s;
  flex-shrink: 0;
}
.back-btn:hover {
  background: #f0f0f0;
  color: #1677ff;
  border-color: #1677ff;
}
.share-info {
  min-width: 0;
}
.share-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 15px;
  font-weight: 600;
  color: #1a1a1a;
}
.chat-icon {
  color: #1677ff;
  flex-shrink: 0;
}
.share-meta {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 4px;
  flex-wrap: wrap;
}
.meta-text {
  font-size: 12px;
  color: #999;
}
.expire-tag {
  display: inline-block;
  background: #fff7e6;
  color: #d48806;
  border-radius: 4px;
  padding: 1px 8px;
  font-size: 12px;
}

/* 正文区 */
.share-body {
  flex: 1;
  padding: 24px;
}
.state-tip {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  padding: 80px 0;
  color: #999;
  font-size: 14px;
}
.state-tip.error {
  color: #f56c6c;
}
.share-content {
  max-width: 860px;
  margin: 0 auto;
  background: #ffffff;
  border-radius: 8px;
  padding: 28px 32px;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.05);
}

/* AI 回答正文（与对话页一致的 Markdown 排版） */
.answer {
  font-size: 14px;
  line-height: 1.9;
  color: #1a1a1a;
  word-break: break-word;
}
.answer :deep(h1), .answer :deep(h2), .answer :deep(h3) {
  margin: 16px 0 8px;
  color: #1a1a1a;
}
.answer :deep(p) {
  margin: 8px 0;
}
.answer :deep(ul), .answer :deep(ol) {
  padding-left: 20px;
  margin: 8px 0;
}
.answer :deep(code) {
  background: #f5f5f5;
  border-radius: 4px;
  padding: 2px 6px;
  font-size: 13px;
  color: #c7254e;
}
.answer :deep(pre) {
  background: #f8f8f8;
  border-radius: 6px;
  padding: 12px 16px;
  overflow-x: auto;
}
.answer :deep(pre code) {
  background: transparent;
  padding: 0;
  color: inherit;
}
.answer :deep(table) {
  border-collapse: collapse;
  width: 100%;
  margin: 8px 0;
}
.answer :deep(th), .answer :deep(td) {
  border: 1px solid #e8e8e8;
  padding: 6px 10px;
  text-align: left;
}
.answer :deep(blockquote) {
  border-left: 3px solid #1677ff;
  margin: 8px 0;
  padding: 4px 12px;
  color: #666;
  background: #f8faff;
}

/* 引用来源 */
.sources {
  margin-top: 24px;
  padding-top: 16px;
  border-top: 1px solid #f0f0f0;
}
.sources-title {
  font-size: 13px;
  font-weight: 600;
  color: #555;
  margin-bottom: 8px;
}
.source-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 10px;
  border-radius: 6px;
  background: #f8f9fb;
  margin-bottom: 6px;
  font-size: 13px;
  color: #333;
}
.source-icon {
  color: #1677ff;
  flex-shrink: 0;
}
.source-name {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.source-category {
  flex-shrink: 0;
  background: #e6f4ff;
  color: #1677ff;
  border-radius: 4px;
  padding: 1px 8px;
  font-size: 12px;
}
</style>

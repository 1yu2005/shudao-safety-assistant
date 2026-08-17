<!--
  SourceView.vue — 知识库原文查看页（来源跳转）
  功能：从 AI 对话「引用来源」点击进入，展示该来源 PDF 的全文文本
  路由：/source?path=<file_path>&source=<文件名>（需登录）
-->
<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowLeft, Document } from '@element-plus/icons-vue'
import { getSourceContent, type SourceContent } from '@/api/ai'

const route = useRoute()
const router = useRouter()

const loading = ref(false)
const source = ref<SourceContent | null>(null)
const errorMsg = ref('')

// 来源文件名：优先取 query.source，兜底取接口返回的 filename
const sourceName = ref((route.query.source as string) || '')

function goBack() {
  router.back()
}

async function loadSource() {
  const path = route.query.path as string
  if (!path) {
    errorMsg.value = '缺少来源文件参数'
    return
  }
  loading.value = true
  errorMsg.value = ''
  try {
    const res = await getSourceContent(path)
    source.value = res.data
    if (!sourceName.value) sourceName.value = res.data.filename
  } catch (e: any) {
    errorMsg.value = e.message || '原文加载失败'
  } finally {
    loading.value = false
  }
}

onMounted(loadSource)
</script>

<template>
  <div class="source-view">
    <!-- 顶部信息栏 -->
    <div class="source-header">
      <button class="back-btn" @click="goBack">
        <el-icon><ArrowLeft /></el-icon>
        返回
      </button>
      <div class="source-info">
        <div class="source-title">
          <el-icon class="doc-icon"><Document /></el-icon>
          <span class="filename">{{ sourceName || '知识库原文' }}</span>
        </div>
        <div class="source-meta" v-if="source">
          <span class="category-tag">{{ source.category }}</span>
          <span class="meta-text">{{ (source.size / 1024).toFixed(1) }} KB</span>
        </div>
      </div>
    </div>

    <!-- 正文区 -->
    <div class="source-body">
      <div v-if="loading" class="state-tip">
        <el-icon class="is-loading" :size="28"><Document /></el-icon>
        <span>正在加载原文...</span>
      </div>
      <div v-else-if="errorMsg" class="state-tip error">
        <span>{{ errorMsg }}</span>
      </div>
      <div v-else-if="source" class="source-content">
        <pre>{{ source.content }}</pre>
      </div>
    </div>
  </div>
</template>

<style scoped>
.source-view {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 60px);
  background: #f5f5f5;
}

/* 顶部信息栏 */
.source-header {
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
.source-info {
  min-width: 0;
}
.source-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 15px;
  font-weight: 600;
  color: #1a1a1a;
}
.doc-icon {
  color: #1677ff;
  flex-shrink: 0;
}
.filename {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.source-meta {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 4px;
}
.category-tag {
  display: inline-block;
  background: #e6f4ff;
  color: #1677ff;
  border-radius: 4px;
  padding: 1px 8px;
  font-size: 12px;
}
.meta-text {
  font-size: 12px;
  color: #999;
}

/* 正文区 */
.source-body {
  flex: 1;
  overflow-y: auto;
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
.source-content {
  background: #ffffff;
  border-radius: 8px;
  padding: 24px 28px;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.05);
}
.source-content pre {
  margin: 0;
  font-family: 'Microsoft YaHei', 'PingFang SC', sans-serif;
  font-size: 14px;
  line-height: 1.9;
  color: #1a1a1a;
  white-space: pre-wrap;
  word-break: break-word;
}
</style>

<!--
  KbManage.vue — 知识库管理（E4 知识库管理 / H2 文档失效机制）
  管理员上传/删除 PDF 文档、手动重建索引；上传/删除后后端自动全量重建，
  文档列表展示索引状态（pending/indexed/failed）与版本号。
  路由：/admin/kb（仅 admin）
-->
<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  getKbDocuments,
  uploadKbDocument,
  deleteKbDocument,
  rebuildKbIndex,
} from '@/api/admin'
import type { KnowledgeDocItem } from '@/api/admin'

const items = ref<KnowledgeDocItem[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const loading = ref(false)
const rebuilding = ref(false)
const uploading = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)

const statusLabels: Record<string, string> = {
  pending: '重建中',
  indexed: '已入索引',
  failed: '重建失败',
}
const statusTypes: Record<string, string> = {
  pending: 'warning',
  indexed: 'success',
  failed: 'danger',
}

onMounted(load)

// 离开页面时清理仍在进行的重建轮询，避免空转请求
onUnmounted(() => {
  if (rebuildTimer) {
    clearInterval(rebuildTimer)
    rebuildTimer = undefined
  }
})

async function load() {
  loading.value = true
  try {
    const res = await getKbDocuments({ page: page.value, page_size: pageSize.value })
    items.value = res.data.items
    total.value = res.data.total
  } catch (e: any) {
    ElMessage.error('加载失败：' + e.message)
  } finally {
    loading.value = false
  }
}

function triggerUpload() {
  fileInput.value?.click()
}

async function onFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  if (!file.name.toLowerCase().endsWith('.pdf')) {
    ElMessage.warning('仅支持 PDF 文档')
    input.value = ''
    return
  }
  uploading.value = true
  try {
    await uploadKbDocument(file)
    ElMessage.success('上传成功，正在后台重建知识库索引')
    await load()
  } catch (e: any) {
    ElMessage.error('上传失败：' + e.message)
  } finally {
    uploading.value = false
    input.value = ''
  }
}

async function handleDelete(row: KnowledgeDocItem) {
  try {
    await ElMessageBox.confirm(`确认删除文档「${row.filename}」？删除后将重建索引，相关引用内容立即失效。`, '删除确认', {
      type: 'warning',
    })
  } catch {
    return
  }
  try {
    await deleteKbDocument(row.id)
    ElMessage.success('已删除，正在后台重建索引')
    await load()
  } catch (e: any) {
    ElMessage.error('删除失败：' + e.message)
  }
}

// 重建状态轮询定时器（需跨函数访问，便于 onUnmounted 清理）
let rebuildTimer: number | undefined

async function handleRebuild() {
  rebuilding.value = true
  try {
    await rebuildKbIndex()
    ElMessage.success('已触发全量重建')
    // 轮询刷新状态直到全部重建完成
    if (rebuildTimer) clearInterval(rebuildTimer)
    rebuildTimer = window.setInterval(async () => {
      await load()
      if (items.value.every((i) => i.status !== 'pending')) {
        clearInterval(rebuildTimer)
        rebuildTimer = undefined
      }
    }, 3000)
  } catch (e: any) {
    ElMessage.error('重建失败：' + e.message)
  } finally {
    rebuilding.value = false
  }
}
</script>

<template>
  <div class="kb-page">
    <el-card>
      <template #header>
        <div class="header-row">
          <span>知识库文档</span>
          <div>
            <el-button :loading="rebuilding" @click="handleRebuild">全量重建索引</el-button>
            <el-button type="primary" :loading="uploading" @click="triggerUpload">
              上传 PDF
            </el-button>
            <input
              ref="fileInput"
              type="file"
              accept=".pdf,application/pdf"
              style="display: none"
              @change="onFileChange"
            />
          </div>
        </div>
      </template>

      <el-table v-loading="loading" :data="items" size="small">
        <el-table-column prop="filename" label="文件名" min-width="240" show-overflow-tooltip />
        <el-table-column label="类型" width="90">
          <template #default="{ row }">
            {{ row.doc_type === 'law' ? '法规' : row.doc_type === 'case' ? '案例' : '规程' }}
          </template>
        </el-table-column>
        <el-table-column label="版本" width="70" prop="version" align="center" />
        <el-table-column label="状态" width="100" align="center">
          <template #default="{ row }">
            <el-tag :type="statusTypes[row.status] as any">{{ statusLabels[row.status] }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="chunk_count" label="Chunk 数" width="90" align="right">
          <template #default="{ row }">{{ row.chunk_count ?? '-' }}</template>
        </el-table-column>
        <el-table-column prop="uploader_name" label="上传人" width="100">
          <template #default="{ row }">{{ row.uploader_name || '-' }}</template>
        </el-table-column>
        <el-table-column prop="created_at" label="上传时间" width="170" />
        <el-table-column label="操作" width="90" align="center">
          <template #default="{ row }">
            <el-button link type="danger" @click="handleDelete(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <el-pagination
        v-model:current-page="page"
        :page-size="pageSize"
        :total="total"
        layout="total, prev, pager, next"
        style="margin-top: 12px; justify-content: flex-end"
        @current-change="load"
      />
    </el-card>
  </div>
</template>

<style scoped>
.header-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
</style>

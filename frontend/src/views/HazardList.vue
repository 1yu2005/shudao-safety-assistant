<!-- views/HazardList.vue — 隐患管理列表页
  职责：展示隐患分页列表，支持状态/等级/关键词筛选、排序、分页切换、
        行点击跳转详情、以及右上角「+ 上报隐患」弹窗（内嵌 HazardReportForm 子组件）。
  权限：admin / safety_officer 可见全部，employee 仅自己上报的（由后端过滤，前端不处理）。 -->
<template>
  <div class="hazard-list">
    <!-- 顶栏：标题 + 上报按钮 -->
    <div class="header">
      <h2>隐患管理</h2>
      <el-button type="primary" @click="reportDialogVisible = true">+ 上报隐患</el-button>
    </div>

    <!-- 筛选栏 -->
    <div class="filter-bar">
      <el-select v-model="filters.status" placeholder="状态" clearable style="width: 130px">
        <el-option label="待处理" value="pending" />
        <el-option label="处理中" value="processing" />
        <el-option label="待验收" value="reviewing" />
        <el-option label="已闭环" value="closed" />
        <el-option label="已驳回" value="rejected" />
      </el-select>
      <el-select v-model="filters.level" placeholder="等级" clearable style="width: 130px">
        <el-option label="重大" value="critical" />
        <el-option label="较大" value="major" />
        <el-option label="一般" value="minor" />
        <el-option label="轻微" value="slight" />
      </el-select>
      <el-input
        v-model="filters.keyword"
        placeholder="关键词搜索标题/描述"
        clearable
        style="width: 220px"
        @keyup.enter="handleSearch"
      />
      <el-button type="primary" @click="handleSearch">查询</el-button>
    </div>

    <!-- 数据表格 -->
    <el-table
      v-loading="loading"
      :data="items"
      stripe
      style="width: 100%"
      @row-click="goToDetail"
    >
      <el-table-column label="编号" prop="id" width="80" />
      <el-table-column label="标题" prop="title" min-width="180" show-overflow-tooltip />
      <el-table-column label="等级" width="100">
        <template #default="{ row }">
          <el-tag size="small" :style="tagStyle(LEVEL_META[row.level]?.color)">{{ levelLabel(row.level) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag size="small" :style="tagStyle(STATUS_META[row.status]?.color)">{{ statusLabel(row.status) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="上报人" prop="reporter_name" width="120" />
      <el-table-column label="上报时间" width="160">
        <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
      </el-table-column>
    </el-table>

    <!-- 分页 -->
    <div class="pagination-wrapper">
      <el-pagination
        v-model:current-page="pagination.currentPage"
        v-model:page-size="pagination.pageSize"
        :total="pagination.total"
        layout="total, sizes, prev, pager, next, jumper"
        :page-sizes="[10, 20, 50]"
        @size-change="handleSearch"
        @current-change="fetchList"
      />
    </div>

    <!-- 上报隐患弹窗 -->
    <el-dialog v-model="reportDialogVisible" title="上报隐患" width="640px" append-to-body>
      <HazardReportForm :prefill="prefillSuggestion" @close="onReportClosed" />
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
// 隐患列表页：Composition API + Element Plus + Pinia
import { reactive, ref, onMounted } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { getHazardList, type HazardListItem } from '@/api/hazards'
import HazardReportForm from '@/components/HazardReportForm.vue'
// UI 优化批次 4：等级/状态语义元数据统一来源
import { LEVEL_META, STATUS_META, levelLabel, statusLabel, tagStyle } from '@/utils/statusMeta'

const router = useRouter()
const route = useRoute()

// ---- 状态 ----
const items = ref<HazardListItem[]>([])
const loading = ref(false)
const reportDialogVisible = ref(false)
// 一键转上报的预填建议（隐患识别页通过 sessionStorage 传递）
const prefillSuggestion = ref<{
  title?: string
  description?: string
  level?: string
  category?: string
} | null>(null)

// 筛选条件（初始为空字符串 = 全部）
const filters = reactive({
  status: '',
  level: '',
  keyword: '',
})

// 分页状态
const pagination = reactive({
  currentPage: 1,
  pageSize: 20,
  total: 0,
})

// ---- 数据加载 ----
async function fetchList() {
  loading.value = true
  try {
    const params = {
      status: filters.status || undefined,
      level: filters.level || undefined,
      keyword: filters.keyword || undefined,
      page: pagination.currentPage,
      page_size: pagination.pageSize,
      sort_by: 'created_at',
      sort_order: 'desc',
    }
    const res: any = await getHazardList(params)
    items.value = res.data.items
    pagination.total = res.data.total
  } catch (e) {
    // 错误提示已由 request.ts 拦截器弹出，这里兜底日志
    console.error('加载隐患列表失败', e)
  } finally {
    loading.value = false
  }
}

// 点击查询：重置页码到第 1 页再请求，避免停留在已不存在的页
function handleSearch() {
  pagination.currentPage = 1
  fetchList()
}

// ---- 展示映射 ----
// 等级/状态中文与语义色统一来自 utils/statusMeta.ts（此处删除本地重复定义）

// 时间格式化：2026-08-10 09:30（避免引入 dayjs 依赖，使用原生 Date）
function formatDate(time: string) {
  const d = new Date(time)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

// ---- 交互 ----
// 行点击 → 跳转详情页
function goToDetail(row: HazardListItem) {
  router.push(`/hazards/${row.id}`)
}

// 上报弹窗关闭：刷新列表以显示新数据
function onReportClosed() {
  reportDialogVisible.value = false
  fetchList()
}

// 页面挂载后加载数据；支持从看板/快捷入口带入状态筛选与上报弹窗
onMounted(() => {
  // 从看板统计卡片跳入时携带状态筛选（如 /hazards?status=pending）
  if (route.query.status && typeof route.query.status === 'string') {
    filters.status = route.query.status
  }
  fetchList()
  if (route.query.report === '1') {
    // 隐患识别页「一键转上报」会写入预填建议，读取后一并带入弹窗
    const raw = sessionStorage.getItem('recognition_suggestion')
    if (raw) {
      try {
        prefillSuggestion.value = JSON.parse(raw)
      } catch (e) {
        console.warn('解析识别预填建议失败', e)
      } finally {
        sessionStorage.removeItem('recognition_suggestion')
      }
    }
    reportDialogVisible.value = true
  }
})
</script>

<style scoped>
.hazard-list {
  padding: 20px;
}
.header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}
.filter-bar {
  display: flex;
  gap: 12px;
  align-items: center;
  margin-bottom: 16px;
}
.pagination-wrapper {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}
</style>

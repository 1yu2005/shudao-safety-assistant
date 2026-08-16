<!--
  views/Dashboard.vue — 安全管理数据看板首页（Day 5 阶段二：5.2）
  布局：4 统计卡片 + 上报趋势折线 / 等级分布环形 + 分类柱状 / 部门横向柱状 + 最近提交表格。
  数据：onMounted 一次性拉取 + 顶部「刷新」手动重拉，不做自动轮询（开发流程 5.7.5）。
  图表：echarts@6（已安装，直接使用，不新增依赖）。
  权限：admin/safety_officer 全局 / employee 仅本人，由后端过滤，前端不处理。
-->
<template>
  <div class="dashboard">
    <!-- 顶栏：标题 + 刷新 -->
    <div class="header">
      <h2>📊 安全管理数据看板</h2>
      <el-button type="primary" :loading="loading" @click="loadAll">刷新</el-button>
    </div>

    <!-- 统计卡片 ×4：总数 / 待处理 / 处理中 / 已关闭（点击跳对应状态列表）
         响应式：<768px 1 列 / 768-1200px 2 列 / ≥1200px 4 列 -->
    <el-row :gutter="16">
      <el-col :xs="24" :sm="12" :lg="6" v-for="card in cards" :key="card.label">
        <div
          class="stat-card card--clickable"
          :style="{ borderTopColor: card.color }"
          @click="goList(card.key)"
        >
          <div class="stat-label">{{ card.label }}</div>
          <div class="stat-value tabular-nums" :style="{ color: card.color }">{{ card.value }}</div>
          <div class="stat-sub">{{ card.key === 'total' ? '全部隐患' : `占总比 ${card.ratio}%` }}</div>
        </div>
      </el-col>
    </el-row>

    <!-- 图表区：趋势 + 等级（响应式：<1200px 1 列 / ≥1200px 2 列） -->
    <el-row :gutter="16" class="chart-row">
      <el-col :xs="24" :lg="12">
        <div class="chart-box">
          <div class="chart-title">
            <span>上报 / 闭环趋势</span>
            <el-radio-group v-model="granularity" size="small" @change="loadTrend">
              <el-radio-button value="day">日</el-radio-button>
              <el-radio-button value="week">周</el-radio-button>
              <el-radio-button value="month">月</el-radio-button>
            </el-radio-group>
          </div>
          <div ref="trendRef" class="chart" role="img" aria-label="上报与闭环趋势图"></div>
        </div>
      </el-col>
      <el-col :xs="24" :lg="12">
        <div class="chart-box">
          <div class="chart-title">隐患等级分布</div>
          <div ref="levelRef" class="chart" role="img" aria-label="隐患等级分布图"></div>
        </div>
      </el-col>
    </el-row>
    <el-row :gutter="16" class="chart-row">
      <el-col :xs="24" :lg="12">
        <div class="chart-box">
          <div class="chart-title">隐患分类分布</div>
          <div ref="categoryRef" class="chart" role="img" aria-label="隐患分类分布图"></div>
        </div>
      </el-col>
      <el-col :xs="24" :lg="12">
        <div class="chart-box">
          <div class="chart-title">部门隐患对比</div>
          <div ref="deptRef" class="chart" role="img" aria-label="部门隐患对比图"></div>
        </div>
      </el-col>
    </el-row>

    <!-- 最近提交的隐患（复用隐患列表 API，前 5 条） -->
    <div class="recent">
      <h3>最近提交的隐患</h3>
      <el-table v-loading="loading" :data="recentItems" stripe @row-click="goDetail">
        <el-table-column label="编号" prop="id" width="80" />
        <el-table-column label="标题" prop="title" min-width="180" show-overflow-tooltip />
        <el-table-column label="等级" width="90">
          <template #default="{ row }">
            <el-tag size="small" :style="tagStyle(LEVEL_META[row.level]?.color)">{{ levelLabel(row.level) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag size="small" :style="tagStyle(STATUS_META[row.status]?.color)">{{ statusLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="上报人" prop="reporter_name" width="110" />
        <el-table-column label="上报时间" width="150">
          <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
        </el-table-column>
      </el-table>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, onUnmounted, nextTick, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import * as echarts from 'echarts'
import { getOverviewStats, getTrendStats, getDepartmentStats, getCategoryDistribution } from '@/api/stats'
import { getHazardList } from '@/api/hazards'
import type { HazardListItem } from '@/api/hazards'
// UI 优化批次 4：等级/状态语义元数据与设计令牌（单一来源）
import {
  LEVEL_META,
  STATUS_META,
  levelLabel,
  statusLabel,
  tagStyle,
  readToken,
} from '@/utils/statusMeta'

const router = useRouter()
const loading = ref(false)

// ---- 统计卡片 ----
// 颜色在 renderCards 时按设计令牌赋值（与 tokens.css 保持单一来源）
const cards = reactive([
  { label: '隐患总数', value: 0, ratio: '—', color: '', key: 'total' },
  { label: '待处理', value: 0, ratio: '—', color: '', key: 'pending' },
  { label: '处理中', value: 0, ratio: '—', color: '', key: 'processing' },
  { label: '已关闭', value: 0, ratio: '—', color: '', key: 'closed' },
])

// 等级/状态语义元数据统一来自 utils/statusMeta.ts（避免多份映射漂移）
function formatDate(v: string) {
  return v ? v.replace('T', ' ').slice(0, 16) : ''
}

// 统计卡片点击 → 跳隐患列表并带状态筛选（总数卡片不带筛选）
function goList(key: string) {
  router.push({ path: '/hazards', query: key === 'total' ? {} : { status: key } })
}

// ---- 图表实例与容器 ----
const trendRef = ref<HTMLDivElement>()
const levelRef = ref<HTMLDivElement>()
const categoryRef = ref<HTMLDivElement>()
const deptRef = ref<HTMLDivElement>()
const charts: Record<string, echarts.ECharts> = {}
const granularity = ref<'day' | 'week' | 'month'>('week')

function initCharts() {
  const mounts: Record<string, HTMLDivElement | undefined> = {
    trend: trendRef.value,
    level: levelRef.value,
    category: categoryRef.value,
    dept: deptRef.value,
  }
  for (const key of Object.keys(mounts)) {
    const el = mounts[key]
    if (el) charts[key] = echarts.init(el)
  }
}

function resizeAll() {
  for (const c of Object.values(charts)) c.resize()
}

// ---- 数据加载 ----
async function loadAll() {
  loading.value = true
  try {
    // 一次性并行拉取（onMounted / 刷新共用）
    const [ov, trend, dept, category, recent] = await Promise.all([
      getOverviewStats(),
      getTrendStats({ granularity: granularity.value }),
      getDepartmentStats(),
      getCategoryDistribution(),
      getHazardList({ page: 1, page_size: 5 }),
    ])
    renderCards(ov.data)
    renderTrend(trend.data.data)
    renderLevel(ov.data.by_level)
    renderCategory(category.data.data)
    renderDept(dept.data.data)
    recentItems.value = (recent.data.items || []).slice(0, 5)
  } catch (e) {
    // 错误提示已由 request.ts 拦截器统一弹出，这里静默
  } finally {
    loading.value = false
  }
}

async function loadTrend() {
  try {
    const trend = await getTrendStats({ granularity: granularity.value })
    renderTrend(trend.data.data)
  } catch (e) {
    // 同上
  }
}

// ---- 渲染 ----
function renderCards(ov: { total: number; by_status: Record<string, number> }) {
  const total = ov.total || 0
  // 卡片色按设计令牌赋值（tokens.css 单一来源）
  cards[0].color = readToken('--color-primary')
  cards[1].color = readToken('--st-pending')
  cards[2].color = readToken('--st-processing')
  cards[3].color = readToken('--st-closed')
  const set = (card: typeof cards[number], v: number, base: number) => {
    card.value = v
    card.ratio = base > 0 ? ((v / base) * 100).toFixed(1) : '0'
  }
  // 总数卡片不显示占比（sub 文案固定为「全部隐患」）
  cards[0].value = total
  cards[0].ratio = '—'
  set(cards[1], ov.by_status?.pending ?? 0, total)
  set(cards[2], ov.by_status?.processing ?? 0, total)
  set(cards[3], ov.by_status?.closed ?? 0, total)
}

function renderTrend(data: { period: string; reported: number; closed: number }[]) {
  const periods = data.map((d) => d.period)
  charts.trend?.setOption({
    // 时间维度切换平滑过渡（周/日/月）
    animationDurationUpdate: 400,
    animationEasingUpdate: 'cubicOut',
    tooltip: { trigger: 'axis' },
    legend: { data: ['上报', '闭环'], top: 0 },
    grid: { left: 40, right: 16, top: 32, bottom: 24 },
    xAxis: { type: 'category', boundaryGap: false, data: periods },
    yAxis: { type: 'value', minInterval: 1 },
    series: [
      { name: '上报', type: 'line', smooth: true, data: data.map((d) => d.reported), itemStyle: { color: readToken('--color-primary') } },
      { name: '闭环', type: 'line', smooth: true, data: data.map((d) => d.closed), itemStyle: { color: readToken('--st-closed') } },
    ],
  })
}

function renderLevel(byLevel: Record<string, number>) {
  const data = Object.entries(byLevel || {}).map(([k, v]) => ({
    name: levelLabel(k),
    value: v,
    itemStyle: { color: readToken(LEVEL_META[k]?.color || '--color-text-secondary') },
  }))
  charts.level?.setOption({
    tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
    legend: { bottom: 0 },
    series: [
      {
        type: 'pie',
        radius: ['40%', '70%'],
        center: ['50%', '45%'],
        data,
        label: { show: true, formatter: '{b} {c} ({d}%)' },
      },
    ],
  })
}

function renderCategory(data: { name: string; count: number }[]) {
  charts.category?.setOption({
    tooltip: { trigger: 'axis' },
    grid: { left: 40, right: 16, top: 24, bottom: 28 },
    xAxis: { type: 'category', data: data.map((d) => d.name), axisLabel: { interval: 0 } },
    yAxis: { type: 'value', minInterval: 1 },
    series: [{ type: 'bar', data: data.map((d) => d.count), itemStyle: { color: readToken('--color-primary-hover') }, barMaxWidth: 40 }],
  })
}

function renderDept(data: { name: string; count: number }[]) {
  const names = data.map((d) => d.name)
  charts.dept?.setOption({
    tooltip: { trigger: 'axis' },
    grid: { left: 90, right: 24, top: 16, bottom: 24 },
    xAxis: { type: 'value', minInterval: 1 },
    yAxis: { type: 'category', data: names },
    series: [{ type: 'bar', data: data.map((d) => d.count), itemStyle: { color: readToken('--color-warning') }, barMaxWidth: 22 }],
  })
}

// ---- 最近提交 ----
const recentItems = ref<HazardListItem[]>([])

function goDetail(row: HazardListItem) {
  router.push(`/hazards/${row.id}`)
}

// ---- 生命周期 ----
onMounted(async () => {
  await nextTick()
  initCharts()
  await loadAll()
  window.addEventListener('resize', resizeAll)
})

onUnmounted(() => {
  window.removeEventListener('resize', resizeAll)
  for (const c of Object.values(charts)) c.dispose()
})
</script>

<style scoped>
.dashboard {
  padding: 4px;
}
.header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}
.stat-card {
  background: #fff;
  border-radius: 8px;
  border: 1px solid #ebeef5;
  border-top: 3px solid #409eff;
  padding: 16px 20px;
  margin-bottom: 16px;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.04);
}
.stat-label {
  font-size: 13px;
  color: #909399;
}
.stat-value {
  font-size: 30px;
  font-weight: 600;
  line-height: 1.4;
}
.stat-sub {
  font-size: 12px;
  color: #c0c4cc;
}
.chart-row {
  margin-bottom: 16px;
}
.chart-box {
  background: #fff;
  border: 1px solid #ebeef5;
  border-radius: 8px;
  padding: 12px;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.04);
}
.chart-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 14px;
  font-weight: 600;
  color: #303133;
  margin-bottom: 8px;
}
.chart {
  width: 100%;
  height: 280px;
}
.recent {
  background: #fff;
  border: 1px solid #ebeef5;
  border-radius: 8px;
  padding: 12px;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.04);
}
.recent h3 {
  margin: 4px 0 12px;
  font-size: 15px;
  color: #303133;
}
</style>

<!--
  Console.vue — 管理员控制台（E3 管理员控制台）
  聚合用户 / 隐患 / AI 会话 / PPT 项目汇总指标 + 近 7 日隐患趋势。
  路由：/admin/console（仅 admin）
-->
<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { getDashboardStats, getLlmCosts, getAIFeedbackStats } from '@/api/admin'
import type { DashboardStats, AIFeedbackStats } from '@/api/admin'

const stats = ref<DashboardStats | null>(null)
const loading = ref(false)

// F10：LLM 成本看板（近 7 天）
const llmCosts = ref<any>(null)

// AI 问答反馈统计（赞/踩条数 + 点赞率 + 最近被踩消息）
const aiFeedback = ref<AIFeedbackStats | null>(null)

const statusLabels: Record<string, string> = {
  pending: '待处理',
  processing: '整改中',
  reviewing: '待验收',
  closed: '已闭环',
  rejected: '已驳回',
}

const sceneLabels: Record<string, string> = {
  chat: 'AI 对话',
  ppt_outline: 'PPT 大纲',
  ppt_content: 'PPT 内容',
  vlm: '图像识别',
}

onMounted(load)

async function load() {
  loading.value = true
  try {
    const res = await getDashboardStats()
    stats.value = res.data
    try {
      const costRes = await getLlmCosts(7)
      llmCosts.value = costRes.data
    } catch {
      // 成本统计接口异常不阻塞控制台整体展示
    }
    try {
      const feedbackRes = await getAIFeedbackStats()
      aiFeedback.value = feedbackRes.data
    } catch {
      // 反馈统计接口异常不阻塞控制台整体展示
    }
  } catch (e: any) {
    ElMessage.error('加载统计数据失败：' + e.message)
  } finally {
    loading.value = false
  }
}

function trendBarHeight(count: number, max: number): string {
  if (!max) return '4px'
  return Math.max(6, Math.round((count / max) * 120)) + 'px'
}
</script>

<template>
  <div v-loading="loading" class="console-page">
    <!-- 指标卡片 -->
    <el-row :gutter="16">
      <el-col :span="6">
        <el-card class="stat-card">
          <div class="stat-value">{{ stats?.users.total ?? '-' }}</div>
          <div class="stat-label">用户总数</div>
          <div class="stat-sub">待审批 {{ stats?.users.pending_approval ?? 0 }} · 管理员 {{ stats?.users.by_role?.admin ?? 0 }}</div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card class="stat-card">
          <div class="stat-value">{{ stats?.hazards.total ?? '-' }}</div>
          <div class="stat-label">隐患总数</div>
          <div class="stat-sub">已闭环 {{ stats?.hazards.closed ?? 0 }} · 闭环率 {{ Math.round((stats?.hazards.rectification_rate ?? 0) * 100) }}%</div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card class="stat-card">
          <div class="stat-value">{{ stats?.chat.messages ?? '-' }}</div>
          <div class="stat-label">AI 对话消息</div>
          <div class="stat-sub">会话数 {{ stats?.chat.sessions ?? 0 }}</div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card class="stat-card">
          <div class="stat-value">{{ stats?.ppt.total ?? '-' }}</div>
          <div class="stat-label">PPT 项目</div>
          <div class="stat-sub">已完成 {{ stats?.ppt.completed ?? 0 }}</div>
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="16" style="margin-top: 16px">
      <!-- 隐患状态分布 -->
      <el-col :span="12">
        <el-card header="隐患状态分布">
          <el-table :data="Object.entries(stats?.hazards.by_status ?? {})" size="small">
            <el-table-column label="状态">
              <template #default="{ row }">{{ statusLabels[row[0]] || row[0] }}</template>
            </el-table-column>
            <el-table-column label="数量" prop="1" align="right" />
            <el-table-column label="占比">
              <template #default="{ row }">
                {{ stats?.hazards.total ? Math.round((row[1] / stats.hazards.total) * 100) : 0 }}%
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-col>

      <!-- 近 7 日隐患趋势 -->
      <el-col :span="12">
        <el-card header="近 7 日隐患上报趋势">
          <div v-if="stats?.hazards.trend_7d?.length" class="trend">
            <div v-for="d in stats.hazards.trend_7d" :key="d.date" class="trend-col">
              <div class="trend-bar" :style="{ height: trendBarHeight(d.count, Math.max(...stats!.hazards.trend_7d.map((x) => x.count))) }">
                <span class="trend-count">{{ d.count }}</span>
              </div>
              <div class="trend-date">{{ d.date.slice(5) }}</div>
            </div>
          </div>
          <el-empty v-else description="暂无趋势数据" />
        </el-card>
      </el-col>
    </el-row>

    <!-- F10：LLM 成本与调用量看板 -->
    <el-row :gutter="16" style="margin-top: 16px">
      <el-col :span="24">
        <el-card header="LLM 调用成本（近 7 天）">
          <template v-if="llmCosts">
            <div class="cost-summary">
              <div class="cost-item">
                <div class="cost-value">¥{{ llmCosts.total.cost.toFixed(4) }}</div>
                <div class="cost-label">总成本</div>
              </div>
              <div class="cost-item">
                <div class="cost-value">{{ llmCosts.total.calls }}</div>
                <div class="cost-label">调用次数</div>
              </div>
              <div class="cost-item">
                <div class="cost-value">{{ llmCosts.total.prompt_tokens + llmCosts.total.completion_tokens }}</div>
                <div class="cost-label">总 Token</div>
              </div>
            </div>
            <el-table :data="llmCosts.by_scene" size="small" style="margin-top: 8px">
              <el-table-column label="场景">
                <template #default="{ row }">{{ sceneLabels[row.scene] || row.scene }}</template>
              </el-table-column>
              <el-table-column label="调用次数" prop="calls" align="right" />
              <el-table-column label="成本（元）" align="right">
                <template #default="{ row }">{{ row.cost.toFixed(4) }}</template>
              </el-table-column>
            </el-table>
          </template>
          <el-empty v-else description="暂无成本数据（LLM 调用日志表为空）" />
        </el-card>
      </el-col>
    </el-row>

    <!-- AI 问答反馈统计（点赞/点踩消费端） -->
    <el-row :gutter="16" style="margin-top: 16px">
      <el-col :span="24">
        <el-card header="AI 回答质量反馈">
          <template v-if="aiFeedback">
            <div class="cost-summary">
              <div class="cost-item">
                <div class="cost-value">{{ aiFeedback.liked }}</div>
                <div class="cost-label">点赞数</div>
              </div>
              <div class="cost-item">
                <div class="cost-value">{{ aiFeedback.disliked }}</div>
                <div class="cost-label">点踩数</div>
              </div>
              <div class="cost-item">
                <div class="cost-value">{{ Math.round(aiFeedback.liked_rate * 100) }}%</div>
                <div class="cost-label">点赞率</div>
              </div>
              <div class="cost-item">
                <div class="cost-value">{{ aiFeedback.total_feedback }}</div>
                <div class="cost-label">总反馈数</div>
              </div>
            </div>
            <template v-if="aiFeedback.recent_disliked?.length">
              <div class="disliked-title">最近被点踩的回答</div>
              <el-table :data="aiFeedback.recent_disliked" size="small">
                <el-table-column label="消息 ID" prop="id" width="90" align="right" />
                <el-table-column label="回答内容（截断）" prop="content" show-overflow-tooltip />
                <el-table-column label="时间" width="170">
                  <template #default="{ row }">
                    {{ row.created_at ? new Date(row.created_at).toLocaleString() : '-' }}
                  </template>
                </el-table-column>
              </el-table>
            </template>
            <el-empty v-else description="暂无被点踩的回答" />
          </template>
          <el-empty v-else description="暂无反馈数据" />
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
.stat-card {
  text-align: center;
}
.stat-value {
  font-size: 28px;
  font-weight: 700;
  color: #409eff;
}
.stat-label {
  color: #666;
  margin-top: 4px;
}
.stat-sub {
  color: #999;
  font-size: 12px;
  margin-top: 4px;
}
.trend {
  display: flex;
  align-items: flex-end;
  gap: 12px;
  height: 160px;
  padding: 0 8px;
}
.trend-col {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: flex-end;
}
.trend-bar {
  width: 100%;
  max-width: 32px;
  background: #409eff;
  border-radius: 4px 4px 0 0;
  display: flex;
  align-items: flex-start;
  justify-content: center;
}
.trend-count {
  color: #666;
  font-size: 12px;
  transform: translateY(-16px);
}
.trend-date {
  margin-top: 6px;
  color: #999;
  font-size: 12px;
}
.cost-summary {
  display: flex;
  gap: 32px;
  padding: 8px 0;
}
.cost-item {
  text-align: center;
}
.cost-value {
  font-size: 22px;
  font-weight: 700;
  color: #409eff;
}
.cost-label {
  color: #999;
  font-size: 12px;
  margin-top: 2px;
}
.disliked-title {
  margin: 16px 0 8px;
  font-size: 13px;
  font-weight: 600;
  color: #666;
}
</style>

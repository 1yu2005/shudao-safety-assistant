<!-- views/HazardDetail.vue — 隐患详情页
  职责：展示隐患详情（信息卡片 + 现场照片）、处理进度时间线，
        并根据「当前用户角色 + 隐患状态」动态显示操作按钮：
          - 派单：admin/safety_officer 在 pending 状态
          - 整改反馈：当前责任人在 processing/rejected 状态
          - 验收：admin/safety_officer 在 reviewing 状态
  数据：H03 详情接口（含 timeline/current_assignment），图片直接使用后端返回的相对路径 /uploads/*。 -->
<template>
  <div class="hazard-detail">
    <!-- 返回列表 -->
    <el-button type="default" @click="router.push('/hazards')">← 返回列表</el-button>
    <h2 class="detail-title">隐患详情 #{{ hazardId }}</h2>

    <!-- 加载 / 空 / 内容 -->
    <div v-if="loading" v-loading="loading" class="loading-area" />
    <el-empty v-else-if="!detail" description="隐患不存在或已被删除" />
    <div v-else class="content">
      <!-- 左侧：信息卡片 -->
      <el-card class="info-card" shadow="never">
        <template #header>
          <div class="card-header">
            <h3 class="hazard-title">{{ detail.hazard.title }}</h3>
            <div class="header-tags">
              <el-tag :type="levelType(detail.hazard.level)" size="small">
                {{ formatLevel(detail.hazard.level) }}
              </el-tag>
              <el-tag :type="statusType(detail.hazard.status)" size="small">
                {{ formatStatus(detail.hazard.status) }}
              </el-tag>
            </div>
          </div>
        </template>

        <el-descriptions :column="1" border>
          <el-descriptions-item label="隐患类别">{{ formatCategory(detail.hazard.category) }}</el-descriptions-item>
          <el-descriptions-item label="位置">{{ detail.hazard.location || '—' }}</el-descriptions-item>
          <el-descriptions-item label="上报人">{{ detail.hazard.reporter_name }}</el-descriptions-item>
          <el-descriptions-item label="上报时间">{{ formatDate(detail.hazard.created_at) }}</el-descriptions-item>
          <el-descriptions-item v-if="detail.hazard.current_assignee_name" label="当前责任人">
            {{ detail.hazard.current_assignee_name }}
          </el-descriptions-item>
          <el-descriptions-item v-if="detail.hazard.deadline" label="整改截止">
            {{ formatDate(detail.hazard.deadline) }}
          </el-descriptions-item>
        </el-descriptions>

        <div class="description">
          <h4>隐患描述</h4>
          <p>{{ detail.hazard.description }}</p>
        </div>

        <div class="image-section">
          <h4>现场照片</h4>
          <div v-if="detail.hazard.images.length > 0" class="image-grid">
            <el-image
              v-for="(img, idx) in detail.hazard.images"
              :key="idx"
              :src="img"
              :preview-src-list="detail.hazard.images"
              :initial-index="idx"
              fit="cover"
              class="hazard-image"
            />
          </div>
          <el-text v-else type="info">暂无图片</el-text>
        </div>
      </el-card>

      <!-- 右侧：操作区 -->
      <div class="action-section">
        <h4>操作</h4>
        <div class="action-buttons">
          <el-button v-if="canAssign" type="primary" @click="openAssignDialog">派单</el-button>
          <el-button v-if="canRectify" type="warning" @click="openRectifyDialog">整改反馈</el-button>
          <el-button v-if="canReview" type="success" @click="openReviewDialog">验收</el-button>
        </div>
        <el-text v-if="!canAssign && !canRectify && !canReview" type="info" size="small">
          当前状态下无可执行操作
        </el-text>
      </div>
    </div>

    <!-- 处理进度时间线 -->
    <div v-if="detail" class="timeline-section">
      <h4>处理进度</h4>
      <el-timeline class="timeline-list">
        <el-timeline-item
          v-for="(item, index) in detail.timeline"
          :key="index"
          :timestamp="formatDate(item.timestamp)"
          :type="getTimelineType(item)"
        >
          <div class="timeline-content">
            <span class="operator">{{ item.operator_name }}</span>
            <span class="action">{{ item.content }}</span>
            <div v-if="item.extra" class="extra">
              <!-- 派单节点：截止日期 -->
              <span v-if="item.type === '派单' && item.extra.deadline">
                截止日期：{{ formatDate(item.extra.deadline) }}
              </span>
              <!-- 整改节点：整改措施（后端仅返回描述 + 是否含照片） -->
              <span v-if="item.type === '整改' && item.extra.description">
                整改措施：{{ item.extra.description }}
                <el-tag v-if="item.extra.has_images" type="success" size="small" style="margin-left: 6px">含整改照片</el-tag>
              </span>
              <!-- 验收节点：结果 + 意见 -->
              <span v-if="item.type === '验收'" :class="item.extra.result === 'approved' ? 'text-success' : 'text-danger'">
                结果：{{ item.extra.result === 'approved' ? '通过' : '驳回' }}
                <span v-if="item.extra.comment">｜意见：{{ item.extra.comment }}</span>
              </span>
            </div>
          </div>
        </el-timeline-item>
      </el-timeline>
    </div>

    <!-- 派单弹窗 -->
    <el-dialog v-model="assignDialogVisible" title="派单" width="500px">
      <el-form :model="assignForm" label-width="100px">
        <el-form-item label="责任人" required>
          <el-select v-model="assignForm.assignee_id" placeholder="选择安全员" style="width: 100%">
            <el-option
              v-for="user in safetyOfficerList"
              :key="user.id"
              :label="user.real_name"
              :value="user.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="截止日期" required>
          <el-date-picker
            v-model="assignForm.deadline"
            type="datetime"
            placeholder="选择整改截止日期"
            :disabled-date="disabledPastDate"
            style="width: 100%"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="assignDialogVisible = false">取消</el-button>
        <el-button
          type="primary"
          :loading="assignSubmitting"
          :disabled="!assignForm.assignee_id || !assignForm.deadline"
          @click="submitAssign"
        >
          提交
        </el-button>
      </template>
    </el-dialog>

    <!-- 整改反馈弹窗 -->
    <el-dialog v-model="rectifyDialogVisible" title="整改反馈" width="600px">
      <el-form :model="rectifyForm" label-width="100px">
        <el-form-item label="整改措施" required>
          <el-input
            v-model="rectifyForm.description"
            type="textarea"
            :rows="4"
            maxlength="500"
            show-word-limit
            placeholder="请描述整改措施（至少 10 个字符）"
          />
        </el-form-item>
        <el-form-item label="整改照片">
          <el-upload
            v-model:file-list="rectifyFileList"
            :http-request="uploadRectifyImage"
            list-type="picture-card"
            :limit="5"
            accept="image/jpeg,image/png,image/gif,image/webp"
            :on-exceed="handleRectifyExceed"
            :on-remove="handleRectifyImageRemove"
          >
            <el-icon><Plus /></el-icon>
          </el-upload>
          <div class="upload-tip">最多上传 5 张整改照片，单张不超过 10MB</div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="rectifyDialogVisible = false">取消</el-button>
        <el-button
          type="primary"
          :loading="rectifySubmitting"
          :disabled="rectifyForm.description.length < 10"
          @click="submitRectify"
        >
          提交
        </el-button>
      </template>
    </el-dialog>

    <!-- 验收弹窗 -->
    <el-dialog v-model="reviewDialogVisible" title="验收" width="500px">
      <el-form :model="reviewForm" label-width="100px">
        <el-form-item label="验收结果" required>
          <el-radio-group v-model="reviewForm.result">
            <el-radio value="approved">通过</el-radio>
            <el-radio value="rejected">驳回</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="reviewForm.result === 'rejected'" label="驳回意见" required>
          <el-input
            v-model="reviewForm.comment"
            type="textarea"
            :rows="3"
            placeholder="请说明驳回原因（必填）"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="reviewDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="reviewSubmitting" @click="submitReview">提交</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
// 隐患详情页：Composition API + Element Plus + Pinia
import { reactive, ref, computed, watch, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import type { UploadRequestOptions, UploadUserFile } from 'element-plus'
import { useAuthStore } from '@/store/auth'
import request from '@/api/request'
import {
  getHazardDetail,
  assignHazard,
  rectifyHazard,
  reviewHazard,
  getUsers,
  type HazardDetailResponse,
  type UserListItem,
  type TimelineItem,
} from '@/api/hazards'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()

// 路由参数：隐患 ID
const hazardId = computed(() => Number(route.params.id))

// ---- 数据状态 ----
const detail = ref<HazardDetailResponse | null>(null)
const loading = ref(true)

// ---- 弹窗状态 ----
const assignDialogVisible = ref(false)
const rectifyDialogVisible = ref(false)
const reviewDialogVisible = ref(false)
const assignSubmitting = ref(false)
const rectifySubmitting = ref(false)
const reviewSubmitting = ref(false)

// ---- 表单 ----
const assignForm = reactive({
  assignee_id: undefined as number | undefined,
  deadline: null as Date | null,
})
const rectifyForm = reactive({ description: '', images: [] as string[] })
const reviewForm = reactive({ result: 'approved', comment: '' })

// 派单弹窗责任人列表（仅安全员，与后端 assign 的角色校验一致）
const safetyOfficerList = ref<UserListItem[]>([])
// 整改照片上传文件列表（用于显示缩略图）
const rectifyFileList = ref<UploadUserFile[]>([])

// ---- 按钮显隐（角色 + 状态 + 责任人）----
// 当前登录用户
const currentUser = computed(() => authStore.userInfo)

// 派单：pending 状态，admin/safety_officer 可操作
const canAssign = computed(
  () =>
    detail.value?.hazard.status === 'pending' &&
    (currentUser.value?.role === 'admin' || currentUser.value?.role === 'safety_officer'),
)

// 整改反馈：processing/rejected 状态，且必须是当前责任人
const canRectify = computed(
  () =>
    (detail.value?.hazard.status === 'processing' || detail.value?.hazard.status === 'rejected') &&
    detail.value?.hazard.current_assignee_id === currentUser.value?.id,
)

// 验收：reviewing 状态，admin/safety_officer 可操作
const canReview = computed(
  () =>
    detail.value?.hazard.status === 'reviewing' &&
    (currentUser.value?.role === 'admin' || currentUser.value?.role === 'safety_officer'),
)

// ---- 数据加载 ----
async function fetchDetail() {
  loading.value = true
  try {
    const res: any = await getHazardDetail(hazardId.value)
    detail.value = res.data
  } catch (e) {
    // 错误提示已由 request.ts 拦截器统一弹出，这里仅兜底日志
    console.error('加载隐患详情失败', e)
    detail.value = null
  } finally {
    loading.value = false
  }
}

// 监听路由参数变化（同一组件切换不同隐患时重新加载）
watch(
  () => route.params.id,
  () => fetchDetail(),
)

// ---- 展示映射（与列表页保持一致）----
function levelType(level: string) {
  const map: Record<string, string> = { critical: 'danger', major: 'warning', minor: 'info', slight: 'primary' }
  return map[level] || 'info'
}
function formatLevel(level: string) {
  const map: Record<string, string> = { critical: '重大', major: '较大', minor: '一般', slight: '轻微' }
  return map[level] || level
}
function statusType(status: string) {
  const map: Record<string, string> = { pending: 'warning', processing: 'primary', reviewing: 'info', closed: 'success', rejected: 'danger' }
  return map[status] || 'info'
}
function formatStatus(status: string) {
  const map: Record<string, string> = { pending: '待处理', processing: '处理中', reviewing: '待验收', closed: '已闭环', rejected: '已驳回' }
  return map[status] || status
}
function formatCategory(category: string) {
  const map: Record<string, string> = { human: '人的不安全行为', object: '物的不安全状态', environment: '环境因素', management: '管理缺陷' }
  return map[category] || category
}

// 时间格式化（避免引入 dayjs 依赖，使用原生 Date）
function formatDate(time: string) {
  const d = new Date(time)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

// 时间线节点颜色：验收通过=绿，验收驳回=红，其余=灰（与验收标准一致）
function getTimelineType(item: TimelineItem): 'primary' | 'success' | 'danger' | 'info' {
  if (item.type === '验收') return item.extra?.result === 'approved' ? 'success' : 'danger'
  return 'info'
}

// ---- 派单 ----
async function openAssignDialog() {
  // 重置上次输入
  assignForm.assignee_id = undefined
  assignForm.deadline = null
  assignDialogVisible.value = true
  try {
    const res: any = await getUsers({ role: 'safety_officer' })
    safetyOfficerList.value = res.data.items
  } catch (e) {
    // 错误提示已由拦截器统一弹出
    console.error('获取安全员列表失败', e)
  }
}

// 禁止选择今天之前的日期（今天可选，具体时间点由后端校验必须为未来）
function disabledPastDate(date: Date) {
  const startOfToday = new Date()
  startOfToday.setHours(0, 0, 0, 0)
  return date.getTime() < startOfToday.getTime()
}

async function submitAssign() {
  if (!assignForm.assignee_id || !assignForm.deadline) {
    ElMessage.warning('请选择责任人和截止日期')
    return
  }
  assignSubmitting.value = true
  try {
    await assignHazard(hazardId.value, {
      assignee_id: assignForm.assignee_id,
      deadline: assignForm.deadline.toISOString(),
    })
    ElMessage.success('派单成功')
    assignDialogVisible.value = false
    await fetchDetail()
  } catch (e) {
    console.error('派单失败', e)
  } finally {
    assignSubmitting.value = false
  }
}

// ---- 整改反馈 ----
// 打开整改弹窗：重置上次输入
function openRectifyDialog() {
  rectifyForm.description = ''
  rectifyForm.images = []
  rectifyFileList.value = []
  rectifyDialogVisible.value = true
}

// 整改照片上传（自定义 http-request，与上报表单一致）
async function uploadRectifyImage(options: UploadRequestOptions) {
  const formData = new FormData()
  formData.append('file', options.file)
  try {
    // request 响应拦截器已保证 code === 0 才 resolve
    const res: any = await request.post('/upload/image', formData)
    rectifyForm.images.push(res.data.url)
    options.onSuccess?.(res.data)
  } catch (e: any) {
    // 错误提示已由 request.ts 拦截器统一弹出，这里仅通知 el-upload 上传失败
    options.onError?.(e as any)
  }
}

function handleRectifyExceed() {
  ElMessage.warning('最多上传 5 张整改照片')
}

// 移除照片时同步从提交数据中删除对应 URL
function handleRectifyImageRemove(file: UploadUserFile) {
  const url = (file as any).response?.url
  if (url) {
    const idx = rectifyForm.images.indexOf(url)
    if (idx > -1) rectifyForm.images.splice(idx, 1)
  }
}

async function submitRectify() {
  if (rectifyForm.description.trim().length < 10) {
    ElMessage.warning('整改措施至少需要 10 个字符')
    return
  }
  rectifySubmitting.value = true
  try {
    await rectifyHazard(hazardId.value, {
      description: rectifyForm.description.trim(),
      images: rectifyForm.images.length > 0 ? rectifyForm.images : undefined,
    })
    ElMessage.success('整改反馈提交成功')
    rectifyDialogVisible.value = false
    rectifyForm.description = ''
    rectifyForm.images = []
    rectifyFileList.value = []
    await fetchDetail()
  } catch (e) {
    console.error('提交整改反馈失败', e)
  } finally {
    rectifySubmitting.value = false
  }
}

// ---- 验收 ----
// 打开验收弹窗：重置上次输入
function openReviewDialog() {
  reviewForm.result = 'approved'
  reviewForm.comment = ''
  reviewDialogVisible.value = true
}

async function submitReview() {
  // 驳回时意见必填（后端不强制，前端提升体验）
  if (reviewForm.result === 'rejected' && !reviewForm.comment.trim()) {
    ElMessage.warning('驳回时请填写意见')
    return
  }
  reviewSubmitting.value = true
  try {
    await reviewHazard(hazardId.value, {
      result: reviewForm.result as 'approved' | 'rejected',
      comment: reviewForm.result === 'rejected' ? reviewForm.comment.trim() : undefined,
    })
    ElMessage.success(reviewForm.result === 'approved' ? '验收通过' : '验收驳回')
    reviewDialogVisible.value = false
    reviewForm.comment = ''
    await fetchDetail()
  } catch (e) {
    console.error('验收失败', e)
  } finally {
    reviewSubmitting.value = false
  }
}

// ---- 初始化 ----
onMounted(fetchDetail)
</script>

<style scoped>
.hazard-detail {
  padding: 20px;
  max-width: 1080px;
  margin: 0 auto;
}
.detail-title {
  margin: 12px 0 20px;
}
.content {
  display: flex;
  gap: 20px;
  align-items: flex-start;
}
.info-card {
  flex: 1;
  min-width: 0;
}
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}
.hazard-title {
  margin: 0;
  font-size: 18px;
}
.header-tags {
  display: flex;
  gap: 8px;
  flex-shrink: 0;
}
.description {
  margin-top: 16px;
}
.description h4,
.image-section h4 {
  margin: 0 0 8px;
  font-size: 14px;
  color: #606266;
}
.description p {
  margin: 0;
  line-height: 1.7;
  white-space: pre-wrap;
}
.image-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}
.hazard-image {
  width: 120px;
  height: 120px;
  border-radius: 4px;
}
.action-section {
  width: 220px;
  flex-shrink: 0;
  border: 1px solid #ebeef5;
  border-radius: 6px;
  padding: 16px;
}
.action-section h4 {
  margin: 0 0 12px;
  font-size: 14px;
  color: #606266;
}
.action-buttons {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.action-buttons .el-button {
  width: 100%;
  margin: 0;
}
.timeline-section {
  margin-top: 24px;
}
.timeline-section h4 {
  margin: 0 0 12px;
  font-size: 14px;
  color: #606266;
}
.timeline-list {
  padding-left: 4px;
}
.timeline-content {
  line-height: 1.6;
}
.timeline-content .operator {
  font-weight: 600;
  margin-right: 6px;
}
.extra {
  margin-top: 4px;
  color: #909399;
  font-size: 13px;
}
.text-success {
  color: #67c23a;
}
.text-danger {
  color: #f56c6c;
}
.loading-area {
  min-height: 200px;
}
.upload-tip {
  width: 100%;
  font-size: 12px;
  color: #909399;
  line-height: 20px;
}
</style>

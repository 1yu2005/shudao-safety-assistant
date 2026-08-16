<!-- views/HazardRecognition.vue — 隐患智能识别独立页面
  职责：用户上传现场照片 → 调用后端 /recognition/detect（YOLOv8 定位 + VLM 语义判定）
        → 展示原图/标注图（Tabs 切换）+ 每个隐患的原因/规范/整改建议列表，
        → 提供「一键转上报」跳转隐患管理并预填识别结果。 -->
<template>
  <div class="recognition-page">
    <div class="header">
      <h2>隐患智能识别</h2>
      <el-button
        v-if="result && result.form_suggestion"
        type="primary"
        @click="goReport"
      >
        一键转上报
      </el-button>
    </div>

    <!-- 图片上传区 -->
    <el-upload
      drag
      :http-request="handleUpload"
      :show-file-list="false"
      accept="image/jpeg,image/png,image/gif,image/webp"
      :disabled="recognizing"
    >
      <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
      <div class="el-upload__text">拖拽或点击上传现场照片</div>
      <template #tip>
        <div class="el-upload__tip">支持 JPG/PNG/GIF/WEBP，单张 ≤ 10MB</div>
      </template>
    </el-upload>

    <!-- 识别中 loading -->
    <div v-if="recognizing" class="loading-box" v-loading="recognizing">
      正在识别隐患（YOLOv8 定位 + 大模型语义分析）…
    </div>

    <!-- 识别结果 -->
    <div v-if="result" class="result-box">
      <!-- 原图 / 标注图切换 -->
      <el-tabs v-model="activeTab">
        <el-tab-pane label="原图" name="original">
          <img :src="result.original_image_url" class="preview-img" alt="原图" />
        </el-tab-pane>
        <el-tab-pane label="标注图" name="annotated">
          <img :src="result.annotated_image_url" class="preview-img" alt="标注图" />
        </el-tab-pane>
      </el-tabs>

      <!-- 隐患列表 -->
      <div v-if="result.detections.length" class="detection-list">
        <h3>识别结果（{{ result.detections.length }} 处）</h3>
        <el-card
          v-for="(d, i) in result.detections"
          :key="i"
          class="detection-card"
          shadow="hover"
        >
          <template #header>
            <div class="card-header">
              <el-tag :type="d.is_violation ? 'danger' : 'info'" size="small">
                {{ d.is_violation ? '违规' : '正常' }} · {{ d.label }} {{ (d.confidence * 100).toFixed(0) }}%
              </el-tag>
              <el-text type="info" size="small" class="bbox-text">
                坐标 [{{ d.bbox.join(', ') }}]
              </el-text>
            </div>
          </template>
          <p><b>原因：</b>{{ d.reason || '未识别到明确违规' }}</p>
          <p><b>违反：</b>{{ d.regulation || '—' }}</p>
          <p><b>建议：</b>{{ d.suggestion || '—' }}</p>
        </el-card>
      </div>
      <el-empty v-else description="未识别到目标（可能为通用场景，可尝试更清晰的现场照片）" />
    </div>
  </div>
</template>

<script setup lang="ts">
// 隐患识别页：上传 → 识别 → 展示标注图与隐患说明 → 一键转上报
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { UploadFilled } from '@element-plus/icons-vue'
import type { UploadRequestOptions } from 'element-plus'
import { detectHazard, type RecognitionResponse } from '@/api/recognition'

const router = useRouter()

// 识别进行中标志（控制上传禁用与 loading 展示）
const recognizing = ref(false)
const result = ref<RecognitionResponse | null>(null)
const activeTab = ref('annotated')

// 自定义上传：调用识别接口
async function handleUpload(options: UploadRequestOptions) {
  recognizing.value = true
  try {
    const res = await detectHazard(options.file as File)
    result.value = res.data
    activeTab.value = 'annotated'
    ElMessage.success('识别完成')
    options.onSuccess?.(res.data)
  } catch (e) {
    // 错误提示已由 request.ts 拦截器统一弹出
    options.onError?.(e as any)
  } finally {
    recognizing.value = false
  }
}

// 一键转上报：把表单建议写入 sessionStorage，跳转隐患管理并触发上报弹窗预填
function goReport() {
  if (!result.value?.form_suggestion) return
  sessionStorage.setItem(
    'recognition_suggestion',
    JSON.stringify(result.value.form_suggestion),
  )
  router.push('/hazards?report=1')
}
</script>

<style scoped>
.recognition-page {
  padding: 20px;
}
.header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}
.loading-box {
  margin-top: 16px;
  padding: 32px;
  text-align: center;
  color: #909399;
  border: 1px dashed #dcdfe6;
  border-radius: 6px;
}
.result-box {
  margin-top: 20px;
}
.preview-img {
  max-width: 100%;
  max-height: 520px;
  border: 1px solid #ebeef5;
  border-radius: 6px;
  display: block;
}
.detection-list {
  margin-top: 16px;
}
.detection-list h3 {
  margin: 16px 0 12px;
  font-size: 15px;
}
.detection-card {
  margin-bottom: 12px;
}
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.bbox-text {
  font-family: monospace;
}
</style>

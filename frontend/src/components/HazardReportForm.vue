<!-- components/HazardReportForm.vue — 隐患上报表单子组件
  职责：收集隐患上报所需字段（标题/等级/类别/位置/描述/现场照片），
        照片自动上传到 /upload/image 收集 URL，同时调用 /recognition/detect 做隐患识别：
          - 自动填充表单（仅填空值，不覆盖用户已输入内容）
          - 图片显示区并列展示「原图」与「识别标注图」，并列出识别原因/建议
        提交时调用 createHazard，成功后触发 close 事件通知父组件关闭。 -->
<template>
  <el-form ref="formRef" :model="form" :rules="rules" label-width="90px" style="padding-right: 20px">
    <el-form-item label="标题" prop="title">
      <el-input v-model="form.title" placeholder="请输入隐患标题" maxlength="200" show-word-limit />
    </el-form-item>

    <el-form-item label="隐患等级" prop="level">
      <el-select v-model="form.level" placeholder="请选择隐患等级" style="width: 100%">
        <el-option label="重大" value="critical" />
        <el-option label="较大" value="major" />
        <el-option label="一般" value="minor" />
        <el-option label="轻微" value="slight" />
      </el-select>
    </el-form-item>

    <el-form-item label="隐患类别" prop="category">
      <el-select v-model="form.category" placeholder="请选择隐患类别" style="width: 100%">
        <el-option label="人的不安全行为" value="human" />
        <el-option label="物的不安全状态" value="object" />
        <el-option label="环境因素" value="environment" />
        <el-option label="管理缺陷" value="management" />
      </el-select>
    </el-form-item>

    <el-form-item label="位置" prop="location">
      <el-input v-model="form.location" placeholder="隐患发生位置（选填）" maxlength="200" />
    </el-form-item>

    <el-form-item label="描述" prop="description">
      <el-input
        v-model="form.description"
        type="textarea"
        :rows="5"
        placeholder="请详细描述隐患情况（至少 10 个字符）"
      />
    </el-form-item>

    <el-form-item label="现场照片" prop="images">
      <el-upload
        v-model:file-list="fileList"
        :http-request="uploadImage"
        list-type="picture-card"
        :limit="5"
        accept="image/jpeg,image/png,image/gif,image/webp"
        :on-exceed="handleExceed"
        :on-remove="handleRemove"
      >
        <el-icon><Plus /></el-icon>
      </el-upload>
      <div class="upload-tip">最多上传 5 张现场照片，单张不超过 10MB；上传后自动识别隐患并填充表单</div>
    </el-form-item>

    <!-- 识别结果：原图 + 标注图并列展示，下方列出识别原因/建议 -->
    <el-form-item v-if="detectionResults.length" label="识别结果">
      <div class="detection-list">
        <div v-for="result in detectionResults" :key="result.url" class="detection-card">
          <div class="image-pair">
            <figure class="image-figure">
              <img :src="result.url" class="detection-img" alt="原图" />
              <figcaption>原图</figcaption>
            </figure>
            <figure class="image-figure">
              <img :src="result.annotatedUrl" class="detection-img" alt="标注图" />
              <figcaption>标注图</figcaption>
            </figure>
          </div>
          <div v-if="result.detections.length" class="reason-list">
            <div v-for="(d, i) in result.detections" :key="i" class="reason-item">
              <el-tag :type="d.is_violation ? 'danger' : 'info'" size="small">
                {{ d.label }} {{ (d.confidence * 100).toFixed(0) }}%
              </el-tag>
              <span class="reason-text">{{ d.reason || '未识别到明确违规' }}</span>
              <span v-if="d.suggestion" class="suggestion-text">建议：{{ d.suggestion }}</span>
            </div>
          </div>
          <el-text v-else size="small">未识别到明确目标</el-text>
        </div>
      </div>
    </el-form-item>

    <div style="text-align: right">
      <el-button @click="$emit('close')">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="handleSubmit">提交上报</el-button>
    </div>
  </el-form>
</template>

<script setup lang="ts">
// 上报表单子组件：表单采集 + 自动识别填充 + 提交
import { reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import type { FormInstance, FormRules, UploadRequestOptions, UploadUserFile } from 'element-plus'
import request from '@/api/request'
import { createHazard } from '@/api/hazards'

const emit = defineEmits<{ close: [] }>()

// 一键转上报的预填建议（由 HazardList 从 sessionStorage 读取后传入）
interface PrefillSuggestion {
  title?: string
  description?: string
  level?: string
  category?: string
}
const props = defineProps<{ prefill?: PrefillSuggestion | null }>()

// ---- 表单状态 ----
const formRef = ref<FormInstance>()
const submitting = ref(false)

const form = reactive({
  title: '',
  level: '',
  category: '',
  location: '',
  description: '',
  images: [] as string[], // 已上传成功的图片 URL
})

// 上传组件文件列表（用于显示缩略图）
const fileList = ref<UploadUserFile[]>([])
interface Detection {
  label: string
  confidence: number
  bbox: [number, number, number, number]
  is_violation: boolean
  reason: string
  regulation: string
  suggestion: string
}
interface DetectionResult { url: string; annotatedUrl: string; detections: Detection[] }
const detectionResults = ref<DetectionResult[]>([])

// ---- 表单校验规则 ----
const rules: FormRules = {
  title: [
    { required: true, message: '请输入标题', trigger: 'blur' },
    { min: 2, max: 200, message: '标题长度需在 2-200 字符之间', trigger: 'blur' },
  ],
  level: [{ required: true, message: '请选择隐患等级', trigger: 'change' }],
  category: [{ required: true, message: '请选择隐患类别', trigger: 'change' }],
  description: [
    { required: true, message: '请输入描述', trigger: 'blur' },
    { min: 10, message: '描述至少 10 个字符', trigger: 'blur' },
  ],
}

// ---- 自动填充：仅填空值，绝不覆盖用户已输入内容 ----
function autoFillForm(s?: PrefillSuggestion | null) {
  if (!s) return
  if (!form.title && s.title) form.title = s.title
  if (!form.description && s.description) form.description = s.description
  if (!form.level && s.level) form.level = s.level
  if (!form.category && s.category) form.category = s.category
}

// 监听一键转上报的预填建议
watch(
  () => props.prefill,
  (val) => autoFillForm(val),
  { immediate: true },
)

// ---- 图片上传（自定义 http-request，调用后端 /upload/image + /recognition/detect）----
async function uploadImage(options: UploadRequestOptions) {
  const formData = new FormData()
  formData.append('file', options.file)
  try {
    // request 响应拦截器已保证 code === 0 才 resolve，直接收集 URL
    const res: any = await request.post('/upload/image', formData)
    form.images.push(res.data.url) // 收集上传成功后的图片 URL（原图）
    options.onSuccess?.(res.data)
    // 联动隐患识别（失败不阻塞图片上传和隐患提交）
    try {
      const detectData = new FormData()
      detectData.append('file', options.file)
      const detectionRes: any = await request.post('/recognition/detect', detectData)
      detectionResults.value.push({
        url: res.data.url, // 用户原图（上传返回 URL）
        annotatedUrl: detectionRes.data.annotated_image_url, // 后端标注图
        detections: detectionRes.data.detections || [],
      })
      autoFillForm(detectionRes.data.form_suggestion)
    } catch (error) {
      // 识别属于上报增强能力，失败不阻塞图片上传和隐患提交。
      console.warn('图片识别失败', error)
    }
  } catch (e: any) {
    // 错误提示已由 request.ts 拦截器统一弹出，这里仅通知 el-upload 上传失败
    options.onError?.(e as any)
  }
}

// 超过限制张数时的提示
function handleExceed() {
  ElMessage.warning('最多上传 5 张现场照片')
}

// 删除已上传图片时，同步从 form.images 中移除对应 URL，并清理识别结果
// 注意：自定义 http-request 下，服务端返回的 URL 在 file.response.url，
//      而 file.url 是本地 blob 预览地址，二者不可混用。
function handleRemove(file: UploadUserFile) {
  const url = (file.response as { url?: string } | undefined)?.url
  if (url) {
    form.images = form.images.filter((img) => img !== url)
    detectionResults.value = detectionResults.value.filter((item) => item.url !== url)
  }
}

// ---- 提交 ----
async function handleSubmit() {
  try {
    await formRef.value?.validate()
  } catch {
    return // 校验失败，不提交
  }

  submitting.value = true
  try {
    const payload = {
      title: form.title,
      description: form.description,
      level: form.level,
      category: form.category,
      location: form.location || undefined,
      images: form.images.length > 0 ? form.images : undefined,
    }
    await createHazard(payload)
    ElMessage.success('隐患上报成功')
    emit('close')
  } catch (e) {
    // 错误提示已由 request.ts 响应拦截器统一弹出，这里仅记录日志，避免重复弹窗
    console.error('上报失败', e)
  } finally {
    submitting.value = false
  }
}
</script>

<style scoped>
.upload-tip {
  width: 100%;
  font-size: 12px;
  color: #909399;
  line-height: 20px;
}
.detection-list { display: grid; gap: 12px; width: 100%; }
.detection-card { display: grid; gap: 8px; }
.image-pair {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
}
.image-figure {
  margin: 0;
  text-align: center;
}
.detection-img {
  max-width: 200px;
  max-height: 150px;
  border: 1px solid #dcdfe6;
  border-radius: 4px;
  display: block;
}
.image-figure figcaption {
  font-size: 12px;
  color: #909399;
  margin-top: 4px;
}
.reason-list { display: grid; gap: 6px; }
.reason-item {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.reason-text { font-size: 13px; color: #303133; }
.suggestion-text { font-size: 12px; color: #909399; }
</style>

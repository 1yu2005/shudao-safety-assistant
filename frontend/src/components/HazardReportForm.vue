<!-- components/HazardReportForm.vue — 隐患上报表单子组件
  职责：收集隐患上报所需字段（标题/等级/类别/位置/描述/现场照片），
        照片自动上传到 /upload/image 收集 URL，提交时调用 createHazard，
        成功后触发 close 事件通知父组件（HazardList 弹窗）关闭。 -->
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
      <div class="upload-tip">最多上传 5 张现场照片，单张不超过 10MB</div>
    </el-form-item>

    <el-form-item v-if="detectionResults.length" label="识别结果">
      <div class="detection-list">
        <div v-for="result in detectionResults" :key="result.url" class="detection-card">
          <canvas :ref="(el) => drawDetection(el as HTMLCanvasElement | null, result)" class="detection-canvas" />
          <el-text size="small">
            {{ result.detections.length ? `识别到 ${result.detections.length} 个目标` : '未识别到目标' }}
          </el-text>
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
// 上报表单子组件：仅负责表单采集与提交，不包含列表逻辑
import { reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import type { FormInstance, FormRules, UploadRequestOptions, UploadUserFile } from 'element-plus'
import request from '@/api/request'
import { createHazard } from '@/api/hazards'

const emit = defineEmits<{ close: [] }>()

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
interface Detection { label: string; confidence: number; bbox: [number, number, number, number] }
interface DetectionResult { url: string; detections: Detection[] }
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

// ---- 图片上传（自定义 http-request，调用后端 /upload/image）----
async function uploadImage(options: UploadRequestOptions) {
  const formData = new FormData()
  formData.append('file', options.file)
  try {
    // request 响应拦截器已保证 code === 0 才 resolve，直接收集 URL
    const res: any = await request.post('/upload/image', formData)
    form.images.push(res.data.url) // 收集上传成功后的图片 URL
    options.onSuccess?.(res.data)
    try {
      const detectData = new FormData()
      detectData.append('file', options.file)
      const detectionRes: any = await request.post('/ai/detect_hazard', detectData)
      detectionResults.value.push({ url: res.data.url, detections: detectionRes.data.detections || [] })
    } catch (error) {
      // 检测属于上报增强能力，失败不阻塞图片上传和隐患提交。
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

// 删除已上传图片时，同步从 form.images 中移除对应 URL（验收标准 #8/#13）
// 注意：自定义 http-request 下，服务端返回的 URL 在 file.response.url，
//      而 file.url 是本地 blob 预览地址，二者不可混用。
function handleRemove(file: UploadUserFile) {
  const url = (file.response as { url?: string } | undefined)?.url
  if (url) {
    form.images = form.images.filter((img) => img !== url)
    detectionResults.value = detectionResults.value.filter((item) => item.url !== url)
  }
}

function drawDetection(canvas: HTMLCanvasElement | null, result: DetectionResult) {
  if (!canvas) return
  const image = new Image()
  image.onload = () => {
    const maxWidth = 420
    const scale = Math.min(1, maxWidth / image.naturalWidth)
    canvas.width = image.naturalWidth * scale
    canvas.height = image.naturalHeight * scale
    const context = canvas.getContext('2d')
    if (!context) return
    context.drawImage(image, 0, 0, canvas.width, canvas.height)
    context.strokeStyle = '#f5222d'
    context.fillStyle = '#f5222d'
    context.lineWidth = 2
    context.font = '14px sans-serif'
    result.detections.forEach(({ label, confidence, bbox }) => {
      const [x1, y1, x2, y2] = bbox.map((value) => value * scale)
      context.strokeRect(x1, y1, x2 - x1, y2 - y1)
      const text = `${label} ${(confidence * 100).toFixed(0)}%`
      context.fillRect(x1, Math.max(0, y1 - 18), context.measureText(text).width + 8, 18)
      context.fillStyle = '#fff'
      context.fillText(text, x1 + 4, Math.max(14, y1 - 5))
      context.fillStyle = '#f5222d'
    })
  }
  image.src = result.url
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
.detection-list { display: grid; gap: 10px; width: 100%; }
.detection-card { display: grid; gap: 4px; }
.detection-canvas { max-width: 100%; border: 1px solid #dcdfe6; border-radius: 4px; }
</style>

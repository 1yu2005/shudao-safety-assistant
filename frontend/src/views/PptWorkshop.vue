<template>
  <div class="ppt-workshop">
    <div class="workshop-header">
      <h1>📊 PPT 智能工坊</h1>
      <p>输入主题，AI 自动生成专业安全培训 PPT</p>
    </div>

    <!-- 四步步骤条 -->
    <el-steps :active="currentStep" finish-status="success" class="steps">
      <el-step title="1. 设定主题" />
      <el-step title="2. 编辑大纲" />
      <el-step title="3. 生成PPT" />
      <el-step title="4. 下载预览" />
    </el-steps>

    <!-- 步骤1: 设定主题 -->
    <div v-if="currentStep === 1" class="step-content">
      <el-card class="step-card">
        <template #header>
          <span>📝 输入PPT基本信息</span>
        </template>
        
        <el-form :model="step1Form" :rules="step1Rules" ref="step1FormRef" label-width="120px">
          <el-form-item label="PPT主题" prop="theme">
            <el-input 
              v-model="step1Form.theme" 
              placeholder="请输入PPT主题，如：高处作业安全培训"
              maxlength="200"
              show-word-limit
            />
          </el-form-item>
          
          <el-form-item label="关键词">
            <el-input 
              v-model="step1Form.keywords" 
              placeholder="输入关键词，用逗号分隔（可选）"
            >
              <template #suffix>
                <el-text type="info">{{ step1Form.keywords ? step1Form.keywords.split(',').length : 0 }} 个关键词</el-text>
              </template>
            </el-input>
          </el-form-item>
          
          <el-form-item label="页数" prop="slideCount">
            <el-input-number 
              v-model="step1Form.slideCount" 
              :min="5" 
              :max="20" 
              :step="1"
            />
            <el-text type="info" class="ml-2">5-20页</el-text>
          </el-form-item>
          
          <el-form-item label="模板风格" prop="template">
            <el-select v-model="step1Form.template" placeholder="选择模板风格">
              <el-option 
                v-for="template in templates" 
                :key="template.id" 
                :label="template.name" 
                :value="template.id"
              >
                <div class="template-option">
                  <span>{{ template.name }}</span>
                  <el-tag v-if="template.preview" size="small" type="success">已准备</el-tag>
                </div>
              </el-option>
            </el-select>
          </el-form-item>
          
          <el-form-item label="额外要求">
            <el-input 
              v-model="step1Form.extraRequirements" 
              type="textarea" 
              :rows="3"
              placeholder="特殊要求，如：重点突出防护措施、包含案例等"
            />
          </el-form-item>
          
          <el-form-item label="生成引擎">
            <el-radio-group v-model="step1Form.engine">
              <el-radio value="auto">自动（推荐）</el-radio>
              <el-radio
                value="qianfan"
                :disabled="!quotaInfo?.configured || (quotaInfo?.remaining ?? 0) <= 0"
              >
                百度 AI 引擎
                <el-text v-if="quotaInfo?.configured" type="info" size="small">
                  （今日剩余 {{ quotaInfo.remaining }} 次）
                </el-text>
              </el-radio>
              <el-radio value="local">本地渲染</el-radio>
            </el-radio-group>
          </el-form-item>
        </el-form>
        
        <!-- 生成引擎与额度提示（随用户选择动态展示） -->
        <el-alert
          v-if="quotaInfo"
          :title="engineTipText"
          :type="engineTipType"
          :closable="false"
          show-icon
        />
        
        <div class="step-actions">
          <el-button type="primary" @click="handleStep1Submit" :loading="generating">
            生成大纲
          </el-button>
        </div>
      </el-card>
    </div>

    <!-- 步骤2: 编辑大纲 -->
    <div v-if="currentStep === 2" class="step-content">
      <el-card class="step-card">
        <template #header>
          <span>📋 编辑大纲</span>
        </template>
        
        <div class="outline-header">
          <h3>{{ currentProject?.title }}</h3>
          <el-text type="info">共 {{ currentProject?.outline?.slides.length }} 页</el-text>
        </div>
        
        <div class="slides-list">
          <div 
            v-for="(slide, index) in currentProject?.outline?.slides" 
            :key="index"
            class="slide-item"
          >
            <div class="slide-header">
              <span class="slide-index">{{ index + 1 }}</span>
              <el-input 
                v-model="slide.title" 
                placeholder="页面标题"
                class="slide-title"
              />
              <el-select v-model="slide.layout" placeholder="布局" class="slide-layout">
                <el-option label="封面" value="title" />
                <el-option label="目录" value="contents" />
                <el-option label="内容页" value="content" />
                <el-option label="双栏" value="two_content" />
                <el-option label="结束页" value="end" />
              </el-select>
            </div>
            
            <el-input 
              v-model="slide.content" 
              type="textarea" 
              :rows="4"
              placeholder="页面详细内容..."
              class="slide-content"
            />
            
            <div class="slide-actions">
              <el-button 
                v-if="index > 0" 
                size="small" 
                @click="moveSlide(index, -1)"
              >
                上移
              </el-button>
              <el-button 
                v-if="index < (currentProject?.outline?.slides?.length ?? 0) - 1" 
                size="small" 
                @click="moveSlide(index, 1)"
              >
                下移
              </el-button>
              <el-button size="small" type="danger" @click="removeSlide(index)">
                删除
              </el-button>
              <el-button size="small" @click="addSlide">
                添加页面
              </el-button>
            </div>
          </div>
        </div>
        
        <div class="step-actions">
          <el-button @click="currentStep = 1">上一步</el-button>
          <el-button type="primary" @click="handleStep2Submit" :loading="updating">
            确认大纲并生成
          </el-button>
        </div>
      </el-card>
    </div>

    <!-- 步骤3: 生成中 -->
    <div v-if="currentStep === 3" class="step-content">
      <el-card class="step-card">
        <template #header>
          <span>⚡ 正在生成PPT</span>
        </template>
        
        <div class="generating-content">
          <div class="generating-info">
            <h3>{{ currentProject?.title }}</h3>
            <el-text type="info">预计需要 2-5 分钟</el-text>
            <div v-if="quotaInfo" class="engine-tip">
              <el-tag :type="engineTagType" size="small">
                {{ engineTagText }}
              </el-tag>
            </div>
          </div>
          
          <el-progress 
            :percentage="generationProgress" 
            :status="generationStatus"
            class="progress-bar"
          />
          
          <div class="generating-tips">
            <el-alert 
              :title="generationDetail || defaultDetailText"
              type="info" 
              :closable="false"
            />
          </div>
        </div>
        
        <div class="step-actions">
          <el-button 
            :disabled="generationStatus === 'generating'"
            @click="goBackToEdit"
          >
            返回编辑
          </el-button>
          <el-button 
            type="primary" 
            @click="handleStep3Complete"
            v-if="generationProgress === 100"
          >
            进入下载
          </el-button>
          <el-button 
            type="warning" 
            @click="retryGeneration"
            v-if="generationStatus === 'exception'"
          >
            重新生成
          </el-button>
        </div>
      </el-card>
    </div>

    <!-- 步骤4: 下载预览 -->
    <div v-if="currentStep === 4" class="step-content">
      <el-card class="step-card">
        <template #header>
          <span>🎉 PPT 生成完成</span>
        </template>
        
        <div class="completion-content">
          <div class="completion-info">
            <h3>{{ currentProject?.title }}</h3>
            <el-text type="success">共 {{ currentProject?.outline?.slides.length }} 页</el-text>
          </div>
          
          <div class="ppt-preview">
            <el-empty v-if="!showPreview" description="暂无预览">
              <el-button type="primary" @click="showPreview = true">
                显示预览
              </el-button>
            </el-empty>
            
            <div v-else class="preview-container">
              <div class="preview-placeholder">
                <el-icon size="64"><Document /></el-icon>
                <p>PPT 预览</p>
                <el-text type="info">实际使用中可集成 pptxjs 进行预览</el-text>
              </div>
            </div>
          </div>
          
          <div class="completion-actions">
            <el-button type="primary" @click="downloadPPT">
              📥 下载 PPT
            </el-button>
            <el-button @click="createNewProject">
              🆕 创建新项目
            </el-button>
            <!-- G7：删除项目（后端联动删除生成的 .pptx 文件） -->
            <el-button type="danger" plain @click="handleDeleteProject">
              🗑 删除项目
            </el-button>
          </div>
        </div>
      </el-card>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted, onUnmounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Document } from '@element-plus/icons-vue'
import {
  generateOutline,
  updateOutline,
  submitGenerate,
  getGenerateStatus,
  downloadPPT as downloadPPTApi,
  getTemplates,
  deleteProject,
  getPptQuota,
} from '@/api/ppt'
import type { PptQuotaInfo, PptEngine } from '@/api/ppt'

// 定义项目数据类型
interface PptProject {
  id: number
  title: string
  outline: {
    title: string
    slides: Array<{
      index: number
      title: string
      layout: string
      content: string
    }>
  }
  status: string
  file_path?: string
}

// ========== 响应式数据 ==========
const currentStep = ref(1)
const templates = ref<any[]>([])
const currentProject = ref<PptProject | null>(null)
const generating = ref(false)
const updating = ref(false)
const generationProgress = ref(0)
const generationStatus = ref('')
// E6：进度明细文案（后端 status 接口 detail 字段），未返回时用兜底文案
const generationDetail = ref('')
const defaultDetailText = computed(() =>
  generationProgress.value === 0 ? '正在生成大纲...'
    : generationProgress.value < 100 ? '正在逐页生成内容...' : '生成完成！'
)
const showPreview = ref(false)
const statusPolling = ref<any>(null)
// 百度 AI PPT 引擎当日额度（onMounted 与确认生成时刷新）
const quotaInfo = ref<PptQuotaInfo | null>(null)

// 引擎提示文案与类型（随用户选择动态展示）
const engineTipText = computed(() => {
  if (!quotaInfo.value) return ''
  const engine = step1Form.engine
  if (engine === 'qianfan') {
    return quotaInfo.value.configured
      ? `将强制使用百度 AI 排版引擎（今日剩余免费额度 ${quotaInfo.value.remaining} 次）`
      : '百度 AI 引擎不可用（未配置 API Key），请选择其他引擎'
  }
  if (engine === 'local') {
    return '将使用本地渲染引擎（不消耗百度 AI 免费额度）'
  }
  return quotaInfo.value.engine === 'qianfan'
    ? `自动模式：优先使用百度 AI 排版引擎（今日剩余免费额度 ${quotaInfo.value.remaining} 次），失败自动回退本地渲染`
    : quotaInfo.value.configured
      ? '自动模式：今日百度 AI 免费额度已用完，将使用本地渲染引擎'
      : '自动模式：百度 AI 引擎不可用，将使用本地渲染引擎'
})

const engineTipType = computed(() => {
  if (!quotaInfo.value) return 'info'
  if (step1Form.engine === 'qianfan') {
    return quotaInfo.value.configured && quotaInfo.value.remaining > 0 ? 'info' : 'warning'
  }
  if (step1Form.engine === 'local') return 'info'
  return quotaInfo.value.engine === 'qianfan' ? 'info' : 'warning'
})

// 步骤3 生成中引擎标签（展示用户选择的引擎，实际回退情况由进度 detail 提示）
const engineTagText = computed(() => {
  const engine = step1Form.engine
  if (engine === 'qianfan') return '百度 AI 引擎（强制）'
  if (engine === 'local') return '本地渲染引擎'
  return quotaInfo.value?.engine === 'qianfan' ? '百度 AI 引擎（自动）' : '本地渲染引擎（自动）'
})

const engineTagType = computed(() => {
  const engine = step1Form.engine
  if (engine === 'qianfan') return 'success'
  if (engine === 'local') return 'info'
  return quotaInfo.value?.engine === 'qianfan' ? 'success' : 'info'
})

// ========== 步骤1表单 ==========
const step1FormRef = ref()
const step1Form = reactive({
  theme: '',
  keywords: '',
  slideCount: 10,
  template: 'business_blue',
  extraRequirements: '',
  engine: 'auto' as PptEngine
})

const step1Rules = {
  theme: [
    { required: true, message: '请输入PPT主题', trigger: 'blur' },
    { min: 1, max: 200, message: '主题长度在 1 到 200 个字符', trigger: 'blur' }
  ],
  slideCount: [
    { required: true, message: '请设置页数', trigger: 'blur' },
    { type: 'number', min: 5, max: 20, message: '页数必须在 5-20 之间', trigger: 'blur' }
  ],
  template: [
    { required: true, message: '请选择模板', trigger: 'change' }
  ]
}

// ========== 生命周期 ==========
onMounted(async () => {
  await loadTemplates()
  await loadQuota()
})

onUnmounted(() => {
  if (statusPolling.value) {
    clearInterval(statusPolling.value)
  }
})

// ========== 方法 ==========
// 从 catch 的 unknown 错误中提取可展示消息
// （拦截器 reject 的是 Error/AxiosError：业务失败为 Error(message)，HTTP 错误带 response.data.message）
const getErrMsg = (error: unknown): string => {
  const err = error as { response?: { data?: { message?: string } }; message?: string }
  return err?.response?.data?.message || err?.message || '请求失败'
}

const loadTemplates = async () => {
  try {
    // 拦截器已解包，response 即 {code, message, data}，response.data 为模板数组
    const response = await getTemplates()
    templates.value = response.data || []
  } catch (error) {
    ElMessage.error('加载模板失败')
    templates.value = []
  }
}

// 加载百度 AI PPT 引擎额度（失败不打断页面，按未配置处理）
const loadQuota = async () => {
  try {
    const response = await getPptQuota()
    quotaInfo.value = response.data
  } catch {
    quotaInfo.value = null
  }
}

const handleStep1Submit = async () => {
  try {
    await step1FormRef.value.validate()
    generating.value = true
    
    const keywords = step1Form.keywords 
      ? step1Form.keywords.split(',').map(k => k.trim()).filter(k => k)
      : undefined
    
    const response = await generateOutline({
      theme: step1Form.theme,
      keywords,
      template: step1Form.template,
      slide_count: step1Form.slideCount,
      extra_requirements: step1Form.extraRequirements,
      engine: step1Form.engine
    })
    
    // 拦截器已解包，response.data 即 {project_id, title, outline}
    const responseData = response.data
    
    currentProject.value = {
      id: responseData.project_id,
      title: responseData.title,
      outline: responseData.outline,
      // 后端创建项目时为 outlining，确认大纲（步骤2）后才变为 outline_confirmed
      status: 'outlining'
    }
    
    currentStep.value = 2
    ElMessage.success('大纲生成成功！')
    
  } catch (error) {
    ElMessage.error('大纲生成失败：' + getErrMsg(error))
  } finally {
    generating.value = false
  }
}

const handleStep2Submit = async () => {
  try {
    if (!currentProject.value) {
      ElMessage.error('项目不存在')
      return
    }
    
    updating.value = true
    
    // 1. 保存并确认大纲（后端 status → outline_confirmed）
    await updateOutline(currentProject.value.id, currentProject.value.outline)
    currentProject.value.status = 'outline_confirmed'
    
    // 1.5 刷新引擎额度（决定本次走百度引擎还是本地引擎，用于步骤3提示）
    await loadQuota()
    
    // 2. 触发后台生成（后端 status → generating，随后可轮询进度）
    await submitGenerate(currentProject.value.id)
    currentProject.value.status = 'generating'
    
    currentStep.value = 3
    startStatusPolling()
    
    ElMessage.success('大纲已确认，开始生成PPT')
    
  } catch (error) {
    ElMessage.error('大纲确认失败：' + getErrMsg(error))
  } finally {
    updating.value = false
  }
}

// 轮询起始时间（用于 5 分钟超时判断）
let pollStartTime = 0

const startStatusPolling = () => {
  generationProgress.value = 0
  generationStatus.value = ''
  pollStartTime = Date.now()
  
  statusPolling.value = setInterval(async () => {
    try {
      if (!currentProject.value) {
        clearInterval(statusPolling.value)
        return
      }
      
      const response = await getGenerateStatus(currentProject.value.id)
      // 拦截器已解包，response.data 即 {project_id, status, progress, detail, file_path, created_at}
      const data = response.data

      generationProgress.value = data.progress
      generationStatus.value = data.status
      // E6：进度明细（后端返回阶段描述，如「正在生成第 3/8 页内容」）
      generationDetail.value = data.detail || ''
      
      if (data.status === 'completed') {
        currentProject.value.status = 'completed'
        currentProject.value.file_path = data.file_path ?? undefined
        clearInterval(statusPolling.value)
        ElMessage.success('PPT生成完成！')
      } else if (data.status === 'failed') {
        currentProject.value.status = 'failed'
        generationStatus.value = 'exception'
        clearInterval(statusPolling.value)
        ElMessage.error('PPT生成失败，请重试')
      }
      
      // 生成中超过 5 分钟提示超时
      if (data.status === 'generating' && Date.now() - pollStartTime > 300000) {
        clearInterval(statusPolling.value)
        generationStatus.value = 'exception'
        ElMessage.warning('生成超时，请重试')
      }
      
    } catch (error) {
      console.error('获取状态失败:', error)
    }
  }, 2000)
}

const handleStep3Complete = () => {
  currentStep.value = 4
  if (statusPolling.value) {
    clearInterval(statusPolling.value)
  }
}

// 从生成页返回编辑：停止轮询（生成中/已完成时后端会拒绝编辑，由按钮 disabled 兜底）
const goBackToEdit = () => {
  if (statusPolling.value) {
    clearInterval(statusPolling.value)
  }
  currentStep.value = 2
}

const retryGeneration = async () => {
  try {
    if (!currentProject.value) {
      ElMessage.error('项目不存在')
      return
    }
    
    await submitGenerate(currentProject.value.id)
    startStatusPolling()
    ElMessage.success('重新开始生成')
  } catch (error) {
    ElMessage.error('重新生成失败：' + getErrMsg(error))
  }
}

const downloadPPT = async () => {
  try {
    if (!currentProject.value) {
      ElMessage.error('项目不存在')
      return
    }
    
    // 下载 PPT 文件（blob 流，响应拦截器透传不解析）
    const response = await downloadPPTApi(currentProject.value.id)
    
    // 创建下载链接（response.data 已是 Blob，无需再包一层 new Blob）
    const url = window.URL.createObjectURL(response.data)
    const link = document.createElement('a')
    link.href = url
    link.setAttribute('download', `${currentProject.value.title}.pptx`)
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    window.URL.revokeObjectURL(url)
    
    ElMessage.success('下载成功')
  } catch (error) {
    ElMessage.error('下载失败：' + getErrMsg(error))
  }
}

// G7：删除当前项目（二次确认；生成中后端禁止删除）
const handleDeleteProject = async () => {
  if (!currentProject.value) return
  try {
    await ElMessageBox.confirm(
      `确认删除项目「${currentProject.value.title}」？生成的 PPT 文件将一并删除，且不可恢复。`,
      '删除确认',
      { type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await deleteProject(currentProject.value.id)
    ElMessage.success('项目已删除')
    currentStep.value = 1
    currentProject.value = null
  } catch (error) {
    ElMessage.error('删除失败：' + getErrMsg(error))
  }
}

const createNewProject = () => {
  currentStep.value = 1
  currentProject.value = null
  Object.assign(step1Form, {
    theme: '',
    keywords: '',
    slideCount: 10,
    template: 'business_blue',
    extraRequirements: ''
  })
}

const moveSlide = (index: number, direction: number) => {
  const slides = currentProject.value?.outline?.slides
  if (!slides) return
  
  const newIndex = index + direction
  
  if (newIndex >= 0 && newIndex < slides.length) {
    // 交换位置
    [slides[index], slides[newIndex]] = [slides[newIndex], slides[index]]
  }
}

const removeSlide = (index: number) => {
  ElMessageBox.confirm('确定要删除这个页面吗？', '提示', {
    confirmButtonText: '确定',
    cancelButtonText: '取消',
    type: 'warning'
  }).then(() => {
    const slides = currentProject.value?.outline?.slides
    if (slides && index >= 0 && index < slides.length) {
      slides.splice(index, 1)
      ElMessage.success('页面已删除')
    }
  }).catch(() => {
    // 取消删除
  })
}

const addSlide = () => {
  const slides = currentProject.value?.outline?.slides
  if (!slides) return
  
  const newSlide = {
    index: slides.length + 1,
    title: '新页面',
    layout: 'content',
    content: '请输入页面内容...'
  }
  slides.push(newSlide)
}
</script>

<style scoped>
.ppt-workshop {
  max-width: 1200px;
  margin: 0 auto;
  padding: 20px;
}

.workshop-header {
  text-align: center;
  margin-bottom: 40px;
}

.workshop-header h1 {
  font-size: 32px;
  color: #1A3A5C;
  margin-bottom: 10px;
}

.workshop-header p {
  color: #666;
  font-size: 16px;
}

.steps {
  margin-bottom: 40px;
}

.step-content {
  margin-top: 30px;
}

.step-card {
  border-radius: 8px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.1);
}

.step-actions {
  margin-top: 30px;
  text-align: center;
}

.step-actions .el-button {
  margin: 0 10px;
}

.outline-header {
  margin-bottom: 20px;
  padding-bottom: 15px;
  border-bottom: 1px solid #eee;
}

.outline-header h3 {
  margin: 0;
  color: #1A3A5C;
}

.slides-list {
  max-height: 600px;
  overflow-y: auto;
}

.slide-item {
  border: 1px solid #eee;
  border-radius: 6px;
  margin-bottom: 15px;
  padding: 15px;
}

.slide-header {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
}

.slide-index {
  width: 30px;
  height: 30px;
  background: #1A3A5C;
  color: white;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: bold;
}

.slide-title {
  flex: 1;
}

.slide-layout {
  width: 100px;
}

.slide-content {
  margin-bottom: 10px;
}

.slide-actions {
  text-align: right;
}

.slide-actions .el-button {
  margin-left: 5px;
}

.generating-content {
  text-align: center;
  padding: 40px 0;
}

.generating-info h3 {
  margin-bottom: 10px;
  color: #1A3A5C;
}

.progress-bar {
  margin: 20px 0;
  max-width: 400px;
  margin-left: auto;
  margin-right: auto;
}

.generating-tips {
  margin-top: 20px;
}

.engine-tip {
  margin-top: 8px;
}

.completion-content {
  text-align: center;
}

.completion-info h3 {
  margin-bottom: 10px;
  color: #1A3A5C;
}

.ppt-preview {
  margin: 30px 0;
  max-width: 600px;
  margin-left: auto;
  margin-right: auto;
}

.preview-placeholder {
  border: 2px dashed #ddd;
  border-radius: 8px;
  padding: 40px;
  background: #f9f9f9;
}

.preview-placeholder p {
  margin: 10px 0;
  font-size: 16px;
  color: #666;
}

.completion-actions {
  margin-top: 30px;
}

.completion-actions .el-button {
  margin: 0 10px;
}

.ml-2 {
  margin-left: 8px;
}
</style>
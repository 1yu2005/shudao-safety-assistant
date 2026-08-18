import request, { get, post, put, del } from './request'

// ========== 接口类型定义 ==========

export interface SlideItem {
  index: number
  title: string
  layout: string
  content: string
}

export interface OutlineData {
  title: string
  slides: SlideItem[]
}

// 生成引擎：auto=自动（百度优先，失败回退本地）/ qianfan=强制百度AI / local=强制本地渲染
export type PptEngine = 'auto' | 'qianfan' | 'local'

// 百度 AI PPT 引擎当日免费额度（/ppt/quota 返回）
export interface PptQuotaInfo {
  engine: 'qianfan' | 'local'
  configured: boolean
  used: number
  limit: number
  remaining: number
}

// ========== API 封装函数 ==========

// 生成PPT大纲（后端创建项目，status=outlining）
export const generateOutline = (data: {
  theme: string
  keywords?: string[]
  template?: string
  slide_count?: number
  extra_requirements?: string
  engine?: PptEngine
}) => post<{ project_id: number; title: string; outline: OutlineData }>('/ppt/outline', data)

// 更新大纲并确认（status → outline_confirmed）
export const updateOutline = (id: number, outline: OutlineData) =>
  put<{ project_id: number; status: string }>(`/ppt/outline/${id}`, { outline })

// 开始生成PPT（status → generating，后台异步逐页生成）
export const submitGenerate = (id: number) =>
  post<{ project_id: number; status: string }>(`/ppt/generate/${id}`)

// 获取生成状态
export const getGenerateStatus = (id: number) =>
  get<{
    project_id: number
    status: string
    progress: number
    detail: string
    file_path: string | null
    engine: PptEngine
    created_at: string
  }>(`/ppt/status/${id}`)

// 下载PPT文件（blob 流，响应拦截器透传整个 AxiosResponse 不解析）
export const downloadPPT = (id: number) =>
  request.get(`/ppt/download/${id}`, {
    responseType: 'blob',
  })

// 获取模板列表（内置 + 管理员上传合并）
export const getTemplates = () => get<any[]>('/ppt/templates')

// 删除PPT项目（G7：后端联动删除生成的 .pptx 文件）
export const deleteProject = (id: number) => del(`/ppt/projects/${id}`)

// 查询百度 AI PPT 引擎当日免费额度（用于生成前引擎/额度提示）
export const getPptQuota = () => get<PptQuotaInfo>('/ppt/quota')

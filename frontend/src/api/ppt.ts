import request from './request'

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

// ========== API 封装函数 ==========

/**
 * 生成PPT大纲
 */
export const generateOutline = (data: {
  theme: string
  keywords?: string[]
  template?: string
  slide_count?: number
  extra_requirements?: string
}) => {
  return request.post('/ppt/outline', data)
}

/**
 * 更新大纲并确认
 */
export const updateOutline = (id: number, outline: OutlineData) => {
  return request.put(`/ppt/outline/${id}`, { outline })
}

/**
 * 开始生成PPT
 */
export const submitGenerate = (id: number) => {
  return request.post(`/ppt/generate/${id}`)
}

/**
 * 获取生成状态
 */
export const getGenerateStatus = (id: number) => {
  return request.get(`/ppt/status/${id}`)
}

/**
 * 下载PPT文件（blob 流，响应拦截器透传不解析）
 */
export const downloadPPT = (id: number) => {
  return request.get(`/ppt/download/${id}`, {
    responseType: 'blob'
  })
}

/**
 * 获取模板列表
 */
export const getTemplates = () => {
  return request.get('/ppt/templates')
}

/**
 * 删除PPT项目（G7：后端联动删除生成的 .pptx 文件）
 */
export const deleteProject = (id: number) => {
  return request.delete(`/ppt/projects/${id}`)
}

/**
 * 查询百度 AI PPT 引擎当日免费额度（用于生成前引擎/额度提示）
 */
export interface PptQuotaInfo {
  engine: 'qianfan' | 'local'
  configured: boolean
  used: number
  limit: number
  remaining: number
}

export const getPptQuota = () => {
  return request.get<PptQuotaInfo>('/ppt/quota')
}

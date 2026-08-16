// api/admin.ts — 管理员模块 API 封装（C1/C2/D4/D9）
// 职责：封装管理员用户管理、角色赋予、注册审批、审计日志查询接口。
// 所有接口均要求 admin 角色（后端 require_role 保护，非 admin 返回 403）。
import { get, post, put, del } from './request'

// ---- 类型定义 ----

// 管理员用户列表项（含联系方式/审批状态/最后登录，仅 admin 可见）
export interface AdminUserItem {
  id: number
  username: string
  real_name: string
  role: string
  department: string | null
  phone: string | null
  email: string | null
  avatar_url: string | null
  is_active: boolean
  approval_status: string  // pending / approved / rejected
  created_at: string | null
  last_login: string | null
}

// 管理员用户列表查询参数
export interface AdminUserListParams {
  page: number
  page_size: number
  role?: string
  is_active?: boolean
  search?: string
}

export interface AdminUserListResponse {
  items: AdminUserItem[]
  total: number
  page: number
  page_size: number
}

// 审计日志项
export interface AuditLogItem {
  id: number
  user_id: number
  operator_name: string | null
  action_type: string
  target_type: string
  target_id: number | null
  details: Record<string, any> | null
  ip_address: string | null
  user_agent: string | null
  created_at: string | null
}

export interface AuditLogListParams {
  page: number
  page_size: number
  action_type?: string
  target_type?: string
  user_id?: number
  start_date?: string
  end_date?: string
}

export interface AuditLogListResponse {
  items: AuditLogItem[]
  total: number
  page: number
  page_size: number
}

// 编辑用户非敏感信息（real_name/department/phone/email/avatar_url 均可选）
export interface AdminUserUpdateRequest {
  real_name?: string
  department?: string
  phone?: string
  email?: string
  avatar_url?: string
}

// ---- API 函数 ----

// C1 用户列表（分页 + 筛选）
export function getAdminUsers(params: AdminUserListParams) {
  return get<AdminUserListResponse>('/admin/users', params)
}

// C1 编辑用户非敏感信息
export function updateAdminUser(id: number, data: AdminUserUpdateRequest) {
  return put(`/admin/users/${id}`, data)
}

// C1 禁用账号（D3：需操作人密码二次校验）
export function disableUser(id: number, verificationPassword: string) {
  return put(`/admin/users/${id}/disable`, { verification_password: verificationPassword })
}

// C1 启用账号
export function enableUser(id: number) {
  return put(`/admin/users/${id}/enable`)
}

// C2 赋予/降级角色（D3：需操作人密码二次校验）
export function changeUserRole(id: number, role: string, verificationPassword: string) {
  return put(`/admin/users/${id}/role`, { role, verification_password: verificationPassword })
}

// D9 审批通过
export function approveUser(id: number) {
  return post(`/admin/users/${id}/approve`)
}

// D9 审批拒绝（可填原因）
export function rejectUser(id: number, reason?: string) {
  return post(`/admin/users/${id}/reject`, { reason: reason || null })
}

// D4 审计日志查询
export function getAuditLogs(params: AuditLogListParams) {
  return get<AuditLogListResponse>('/admin/audit-logs', params)
}

// ---- E3 控制台看板 ----

export interface DashboardStats {
  users: { total: number; by_role: Record<string, number>; pending_approval: number }
  hazards: {
    total: number
    closed: number
    rectification_rate: number
    by_status: Record<string, number>
    trend_7d: { date: string; count: number }[]
  }
  chat: { sessions: number; messages: number }
  ppt: { total: number; completed: number }
}

// E3 管理员控制台聚合统计
export function getDashboardStats() {
  return get<DashboardStats>('/admin/dashboard/stats')
}

// F10 LLM 成本与调用量统计（管理端看板）
export function getLlmCosts(days = 7) {
  return get('/admin/llm/costs', { days })
}

// ---- AI 问答反馈统计（点赞/点踩消费端） ----

// 最近被点踩的消息项
export interface DislikedMessageItem {
  id: number
  session_id: number
  content: string
  feedback: number
  created_at: string | null
}

// AI 问答反馈统计结果
export interface AIFeedbackStats {
  total_feedback: number
  liked: number
  disliked: number
  liked_rate: number
  recent_disliked: DislikedMessageItem[]
}

// 管理员：AI 问答反馈统计（赞/踩条数 + 点赞率 + 最近被踩消息）
export function getAIFeedbackStats() {
  return get<AIFeedbackStats>('/admin/ai/feedback-stats')
}

// ---- E4 知识库管理 ----

export interface KnowledgeDocItem {
  id: number
  filename: string
  doc_type: string
  status: string // pending / indexed / failed
  version: number
  chunk_count: number | null
  uploaded_by: number | null
  uploader_name: string | null
  created_at: string
  updated_at: string | null
}

// E4 知识库文档列表
export function getKbDocuments(params: { page?: number; page_size?: number; status?: string }) {
  return get<{ items: KnowledgeDocItem[]; total: number; page: number; page_size: number }>(
    '/admin/kb/documents',
    params,
  )
}

// E4 上传知识库文档（multipart，key=file）
export function uploadKbDocument(file: File) {
  const form = new FormData()
  form.append('file', file)
  return post('/admin/kb/documents', form)
}

// E4/H2 删除知识库文档（联动重建索引）
export function deleteKbDocument(id: number) {
  return del(`/admin/kb/documents/${id}`)
}

// E4 手动全量重建知识库索引
export function rebuildKbIndex() {
  return post('/admin/kb/rebuild')
}

// ---- E5 PPT 模板管理 ----

export interface PptTemplateAdminItem {
  id: number
  template_id: string
  name: string
  description: string | null
  is_default: boolean
  is_builtin: boolean
  file_exists: boolean
  created_at: string | null
}

// E5 管理员：全部模板列表
export function getAdminPptTemplates() {
  return get<PptTemplateAdminItem[]>('/ppt/admin/templates')
}

// E5 管理员：上传 .pptx 模板
export function uploadPptTemplate(file: File) {
  const form = new FormData()
  form.append('file', file)
  return post('/ppt/admin/templates', form)
}

// E5 管理员：设为默认模板
export function setDefaultPptTemplate(templateId: string) {
  return put(`/ppt/admin/templates/${templateId}/default`)
}

// E5 管理员：删除上传模板
export function deletePptTemplate(templateId: string) {
  return del(`/ppt/admin/templates/${templateId}`)
}

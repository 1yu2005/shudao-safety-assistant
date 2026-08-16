// api/admin.ts — 管理员模块 API 封装（C1/C2/D4/D9）
// 职责：封装管理员用户管理、角色赋予、注册审批、审计日志查询接口。
// 所有接口均要求 admin 角色（后端 require_role 保护，非 admin 返回 403）。
import { get, post, put } from './request'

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

// C1 禁用账号
export function disableUser(id: number) {
  return put(`/admin/users/${id}/disable`)
}

// C1 启用账号
export function enableUser(id: number) {
  return put(`/admin/users/${id}/enable`)
}

// C2 赋予/降级角色
export function changeUserRole(id: number, role: string) {
  return put(`/admin/users/${id}/role`, { role })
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

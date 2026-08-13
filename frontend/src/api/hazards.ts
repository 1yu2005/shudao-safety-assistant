// api/hazards.ts — 隐患模块 API 封装
// 职责：封装隐患管理模块全部后端接口调用（H01-H07），返回已解包的统一响应体 {code, message, data}
import { get, post } from './request'

// ---- 类型定义 ----

// 隐患列表查询参数（字段名与后端 Query 参数一一对应）
export interface HazardListParams {
  status?: string
  level?: string
  category?: string
  keyword?: string
  start_date?: string
  end_date?: string
  page: number
  page_size: number
  sort_by?: string
  sort_order?: string
}

// 隐患列表项（精简字段）
export interface HazardListItem {
  id: number
  title: string
  level: string
  status: string
  category: string
  location?: string
  reporter_name: string
  created_at: string
  updated_at: string
}

// 隐患分页列表响应
export interface HazardListResponse {
  items: HazardListItem[]
  total: number
  page: number
  page_size: number
}

// 隐患详情响应（含时间线）
export interface HazardDetailResponse {
  hazard: HazardResponse
  timeline: TimelineItem[]
  latest_rectification: RectificationResponse | null
  latest_review: ReviewResponse | null
  current_assignment: {
    assignee_id: number
    assignee_name: string
    deadline: string | null
  } | null
}

// 隐患核心信息
export interface HazardResponse {
  id: number
  reporter_id: number
  reporter_name: string
  title: string
  description: string
  level: string
  category: string
  status: string
  location?: string
  images: string[]
  created_at: string
  updated_at: string
  current_assignee_id: number | null
  current_assignee_name: string | null
  deadline: string | null
}

// 时间线节点
export interface TimelineItem {
  type: string
  operator_name: string
  content: string
  timestamp: string
  // extra 是任意 JSON（deadline/description/result/comment 等），用 any 方便按需读取
  extra: Record<string, any> | null
}

// 整改记录
export interface RectificationResponse {
  id: number
  description: string
  images: string[]
  submitted_at: string
  operator_name: string
}

// 验收记录
export interface ReviewResponse {
  id: number
  result: string
  comment: string | null
  reviewed_at: string
  reviewer_name: string
}

// 上报隐患请求体
export interface HazardCreateRequest {
  title: string
  description: string
  level: string
  category: string
  location?: string
  images?: string[]
}

// 派单请求体
export interface HazardAssignRequest {
  assignee_id: number
  deadline: string
}

// 整改反馈请求体
export interface RectificationSubmitRequest {
  description: string
  images?: string[]
}

// 验收请求体
export interface ReviewSubmitRequest {
  result: 'approved' | 'rejected'
  comment?: string
}

// 统计数据响应
export interface StatsResponse {
  by_level: Record<string, number>
  by_status: Record<string, number>
  rectification_rate: number
  monthly_trend: { month: string; total: number; closed: number }[]
}

// 用户列表项（派单弹窗选择责任人用）
export interface UserListItem {
  id: number
  username: string
  real_name: string
  role: string
  department: string | null
}

// ---- API 函数（对应 H01-H07 + 用户列表）----

// H01 隐患上报
export function createHazard(data: HazardCreateRequest) {
  return post('/hazards', data)
}

// H02 隐患列表（分页+筛选+排序）
export function getHazardList(params: HazardListParams) {
  return get('/hazards', params)
}

// H03 隐患详情（含时间线）
export function getHazardDetail(id: number) {
  return get<HazardDetailResponse>(`/hazards/${id}`)
}

// H04 派单
export function assignHazard(id: number, data: HazardAssignRequest) {
  return post(`/hazards/${id}/assign`, data)
}

// H05 整改反馈
export function rectifyHazard(id: number, data: RectificationSubmitRequest) {
  return post(`/hazards/${id}/rectify`, data)
}

// H06 验收（通过/驳回）
export function reviewHazard(id: number, data: ReviewSubmitRequest) {
  return post(`/hazards/${id}/review`, data)
}

// H07 统计分析
export function getHazardStats() {
  return get<StatsResponse>('/hazards/stats')
}

// 用户列表（派单责任人选择，按 role 过滤如 safety_officer）
export function getUsers(params?: { role?: string }) {
  return get<{ items: UserListItem[] }>('/users', params)
}

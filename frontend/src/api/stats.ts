// api/stats.ts — 数据看板统计 API 封装（Day 5 阶段二：5.2）
// 职责：封装 5 个统计端点，返回已解包的统一响应体 {code, message, data}
import { get } from './request'

// ---- 类型定义 ----

// 看板总览
export interface StatsOverview {
  total: number
  by_status: Record<string, number>
  by_level: Record<string, number>
  by_category: Record<string, number>
}

// 趋势单点
export interface StatsTrendItem {
  period: string
  reported: number
  closed: number
}

// 分组统计项（部门/地点/分类通用）
export interface StatsGroupItem {
  name: string
  count: number
}

// ---- API 函数 ----

// 看板总览
export function getOverviewStats() {
  return get<StatsOverview>('/hazards/stats/overview')
}

// 上报/闭环趋势（granularity: day/week/month）
export function getTrendStats(params?: {
  start_date?: string
  end_date?: string
  granularity?: 'day' | 'week' | 'month'
}) {
  return get<{ data: StatsTrendItem[] }>('/hazards/stats/trend', params)
}

// 按部门统计
export function getDepartmentStats() {
  return get<{ data: StatsGroupItem[] }>('/hazards/stats/by-department')
}

// 按地点统计
export function getLocationStats() {
  return get<{ data: StatsGroupItem[] }>('/hazards/stats/by-location')
}

// 分类占比（人/物/环境/管理）
export function getCategoryDistribution() {
  return get<{ data: StatsGroupItem[] }>('/hazards/stats/category-distribution')
}

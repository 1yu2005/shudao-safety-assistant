// api/notifications.ts — 消息通知中心 API 封装（E1）
import { get, put } from '@/api/request'

export interface NotificationItem {
  id: number
  type: string
  title: string
  content: string
  related_type: string | null
  related_id: number | null
  is_read: boolean
  created_at: string
}

// 通知分页列表
export function fetchNotifications(params: {
  page?: number
  page_size?: number
  unread_only?: boolean
}) {
  // get() 已自动将第二个参数包装为 { params }，此处直接传 params 对象
  return get<any>('/notifications', params)
}

// 未读数量（顶栏铃铛小红点）
export function fetchUnreadCount() {
  return get<any>('/notifications/unread-count')
}

// 标记单条已读
export function markRead(id: number) {
  return put<any>(`/notifications/${id}/read`)
}

// 全部标记已读
export function markAllRead() {
  return put<any>('/notifications/read-all')
}

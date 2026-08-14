// api/ai.ts — AI 助手模块 API 封装
// 职责：封装 AI 对话模块全部后端接口调用，返回已解包的统一响应体 {code, message, data}
// 注意：SSE 流式对话接口（POST /ai/chat/{id}）因需要 ReadableStream，不走 axios，由组件内用原生 fetch 处理
import { get, post } from './request'

// ---- 类型定义 ----

export interface SessionItem {
  id: number
  title: string
  created_at: string
  updated_at: string
  message_count?: number
}

export interface MessageItem {
  id: number
  session_id: number
  role: 'user' | 'assistant'
  content: string
  feedback: number | null
  sources: Record<string, any>[] | null
  created_at: string
}

// ---- API 函数 ----

// 获取会话列表
export function getSessions() {
  return get<SessionItem[]>('/ai/sessions')
}

// 创建新会话
export function createSession() {
  return post<SessionItem>('/ai/sessions')
}

// 重命名会话
export function renameSession(id: number, title: string) {
  return post(`/ai/sessions/${id}`, { title })  // PATCH 语义，后端路由用 PATCH
}

// 删除会话
export function deleteSession(id: number) {
  return post(`/ai/sessions/${id}/delete`, {})  // DELETE 语义
}

// 获取会话消息列表
export function getMessages(sessionId: number) {
  return get<MessageItem[]>(`/ai/sessions/${sessionId}/messages`)
}

// 消息反馈（点赞/踩）
export function sendFeedback(messageId: number, feedback: 1 | 0) {
  return post(`/ai/feedback/${messageId}`, { feedback })
}

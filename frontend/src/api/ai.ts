// api/ai.ts — AI 助手模块 API 封装
// 职责：封装 AI 对话模块全部后端接口调用，返回已解包的统一响应体 {code, message, data}
// 注意：SSE 流式对话接口（POST /ai/chat/{id}）因需要 ReadableStream，不走 axios，由组件内用原生 fetch 处理
import { del, get, patch, post } from './request'

// ---- 类型定义 ----

export interface SessionItem {
  id: number
  title: string
  created_at: string
  updated_at: string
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

// 删除会话（级联删除其下所有消息）
export function deleteSession(sessionId: number) {
  return del<{ deleted: boolean }>(`/ai/sessions/${sessionId}`)
}

// 重命名会话标题
export function renameSession(sessionId: number, title: string) {
  return patch<SessionItem>(`/ai/sessions/${sessionId}`, { title })
}

// 获取会话消息列表
export function getMessages(sessionId: number) {
  return get<MessageItem[]>(`/ai/sessions/${sessionId}/messages`)
}

// 消息反馈（点赞/踩）
export function sendFeedback(messageId: number, feedback: 1 | 0) {
  return post(`/ai/feedback/${messageId}`, { feedback })
}

// 删除消息及其之后所有消息（编辑用户消息：截断后续对话后重发）
export function deleteMessageFrom(messageId: number) {
  return del<{ deleted: number }>(`/ai/messages/${messageId}`)
}

// 获取知识库原文（来源跳转查看）
export interface SourceContent {
  filename: string
  category: string
  file_path: string
  content: string
  size: number
}

export function getSourceContent(path: string) {
  return get<SourceContent>('/ai/source', { path })
}

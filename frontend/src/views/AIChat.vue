<!--
  AIChat.vue — AI 助手对话页（豆包/DeepSeek 风格）
  功能：会话列表 + 对话区 + SSE 流式接收 + 快捷提问 + 点赞/踩 + 编辑/复制/重新生成
  交互：
    - 左侧会话列表，支持新建/切换/删除会话
    - 右侧对话区，用户消息浅灰气泡右对齐，AI 消息无气泡左对齐
    - SSE 流式接收，逐 token 增量渲染（打字机效果）
    - 用户消息可编辑后重新发送
    - AI 消息下方操作栏：复制、重新生成、点赞/踩
    - 顶部标题栏显示会话名称 + 操作图标
    - 底部快捷提问条，点击直接发起提问
  路由：/ai（需登录）
-->
<script setup lang="ts">
import { ref, nextTick, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { marked } from 'marked'
import { Plus } from '@element-plus/icons-vue'
import type { SessionItem, MessageItem } from '@/api/ai'
import { getSessions, createSession, getMessages, sendFeedback } from '@/api/ai'
import { sanitizeHtml } from '@/utils/sanitize'

// ---------- 状态 ----------
const sessions = ref<SessionItem[]>([])
const currentSession = ref<SessionItem | null>(null)
const messages = ref<MessageItem[]>([])
const input = ref('')
const loading = ref(false)
const chatContainer = ref<HTMLElement | null>(null)
const editingMsgId = ref<number | null>(null)  // 正在编辑的用户消息 ID
const editContent = ref('')  // 编辑中的内容

// 快捷提问（安全领域高频问题，4.12.5 要求 4-6 条）
const quickQuestions = [
  '高处作业有哪些安全要求？',
  '电气作业的防护措施有哪些？',
  '消防安全管理的要点是什么？',
  '受限空间作业需要注意什么？',
  '施工现场常见隐患有哪些？',
]

// ---------- Markdown 渲染 ----------
// H4：AI 回复渲染为 HTML 后经 v-html 注入，必须先经 sanitizeHtml 白名单净化，
// 防止 LLM 输出被注入 <script>/on* 事件等 XSS 载荷。
function renderMarkdown(content: string): string {
  if (!content) return ''
  const rendered = marked.parse(content, {
    breaks: true,
    gfm: true,
  }) as string
  return sanitizeHtml(rendered)
}

// ---------- 会话操作 ----------
async function loadSessions() {
  try {
    const res = await getSessions()
    sessions.value = res.data
  } catch (e: any) {
    ElMessage.error('加载会话列表失败：' + e.message)
  }
}

async function handleCreateSession() {
  try {
    const res = await createSession()
    sessions.value.unshift(res.data)
    switchSession(res.data)
  } catch (e: any) {
    ElMessage.error('创建会话失败：' + e.message)
  }
}

async function switchSession(s: SessionItem) {
  currentSession.value = s
  try {
    const res = await getMessages(s.id)
    messages.value = res.data
    scrollToBottom()
  } catch (e: any) {
    ElMessage.error('加载消息失败：' + e.message)
  }
}

// ---------- 点赞/踩 ----------
async function handleFeedback(msg: MessageItem, value: 1 | 0) {
  try {
    await sendFeedback(msg.id, value)
    msg.feedback = value
    ElMessage.success(value === 1 ? '感谢反馈' : '已记录反馈')
  } catch (e: any) {
    ElMessage.error('反馈失败：' + e.message)
  }
}

// ---------- 复制内容 ----------
async function copyContent(content: string) {
  try {
    await navigator.clipboard.writeText(content)
    ElMessage.success('已复制到剪贴板')
  } catch {
    ElMessage.error('复制失败')
  }
}

// ---------- 编辑用户消息 ----------
function startEdit(msg: MessageItem) {
  editingMsgId.value = msg.id
  editContent.value = msg.content
}

function cancelEdit() {
  editingMsgId.value = null
  editContent.value = ''
}

async function submitEdit(msg: MessageItem) {
  const newContent = editContent.value.trim()
  if (!newContent) {
    ElMessage.warning('内容不能为空')
    return
  }
  // 找到该消息的索引，删除该消息及其后的所有消息（包括 AI 回复）
  const idx = messages.value.findIndex((m) => m.id === msg.id)
  if (idx === -1) return
  messages.value.splice(idx)
  editingMsgId.value = null
  editContent.value = ''
  // 重新发送
  await sendMessage(newContent)
}

// ---------- 重新生成 AI 回复 ----------
async function regenerate(msg: MessageItem) {
  // 找到该 AI 消息的前一条用户消息
  const idx = messages.value.findIndex((m) => m.id === msg.id)
  if (idx <= 0) return
  const userMsg = messages.value[idx - 1]
  // 删除该 AI 消息
  messages.value.splice(idx, 1)
  // 重新发送用户消息
  await sendMessage(userMsg.content)
}

// ---------- 发送消息（SSE 流式）----------
async function sendMessage(text?: string) {
  const content = (text ?? input.value).trim()
  if (!content || loading.value) return
  if (!currentSession.value) {
    ElMessage.warning('请先创建或选择会话')
    return
  }

  input.value = ''
  // 乐观渲染：追加用户消息 + assistant 占位
  messages.value.push({
    id: 0, session_id: currentSession.value.id,
    role: 'user', content, feedback: null, sources: null,
    created_at: new Date().toISOString(),
  })
  messages.value.push({
    id: 0, session_id: currentSession.value.id,
    role: 'assistant', content: '', feedback: null, sources: null,
    created_at: new Date().toISOString(),
  })
  loading.value = true
  scrollToBottom()

  try {
    const token = localStorage.getItem('token')
    const res = await fetch(`/api/v1/ai/chat/${currentSession.value.id}`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${token}`,
      },
      body: JSON.stringify({ message: content }),
    })

    if (res.status === 401) {
      localStorage.removeItem('token')
      localStorage.removeItem('userInfo')
      ElMessage.error('登录已过期，请重新登录')
      window.location.href = '/login'
      return
    }

    const reader = res.body?.getReader()
    if (!reader) throw new Error('无法读取响应流')

    const decoder = new TextDecoder()
    let buffer = ''
    const lastMsg = messages.value[messages.value.length - 1]

    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })

      const frames = buffer.split('\n\n')
      buffer = frames.pop() || ''

      for (const frame of frames) {
        const lines = frame.split('\n')
        const eventLine = lines.find((l) => l.startsWith('event: '))
        const dataLine = lines.find((l) => l.startsWith('data: '))
        if (!eventLine || !dataLine) continue
        const event = eventLine.slice(7).trim()
        const data = JSON.parse(dataLine.slice(6))
        handleEvent(event, data, lastMsg)
      }
    }
  } catch (e: any) {
    ElMessage.error('连接异常：' + e.message)
  } finally {
    loading.value = false
  }
}

function handleEvent(event: string, data: any, lastMsg: MessageItem) {
  if (event === 'token') {
    lastMsg.content += data.content
    scrollToBottom()
  } else if (event === 'done') {
    lastMsg.id = data.message_id
    lastMsg.sources = data.sources
  } else if (event === 'error') {
    lastMsg.content += `\n\n[生成失败] ${data.message}`
  }
}

function scrollToBottom() {
  nextTick(() => {
    if (chatContainer.value) {
      chatContainer.value.scrollTop = chatContainer.value.scrollHeight
    }
  })
}

// ---------- 生命周期 ----------
onMounted(() => {
  loadSessions()
})
</script>

<template>
  <div class="ai-chat-layout">
    <!-- 左侧：会话列表 -->
    <aside class="session-panel">
      <div class="session-header">
        <span class="header-title">会话列表</span>
        <el-button type="primary" size="small" @click="handleCreateSession">
          <el-icon><Plus /></el-icon>
          新建
        </el-button>
      </div>
      <div class="session-list">
        <div
          v-for="s in sessions"
          :key="s.id"
          :class="['session-item', { active: currentSession?.id === s.id }]"
          @click="switchSession(s)"
        >
          <div class="session-title">{{ s.title }}</div>
          <div class="session-time">{{ new Date(s.updated_at).toLocaleDateString() }}</div>
        </div>
        <el-empty v-if="sessions.length === 0" description="暂无会话" />
      </div>
    </aside>

    <!-- 右侧：对话区 -->
    <main class="chat-panel">
      <!-- 顶部标题栏 -->
      <div class="chat-header" v-if="currentSession">
        <div class="chat-header-title">{{ currentSession.title }}</div>
        <div class="chat-header-actions">
          <button class="header-action-btn" title="分享">
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/>
              <line x1="8.59" y1="13.51" x2="15.42" y2="17.49"/><line x1="15.41" y1="6.51" x2="8.59" y2="10.49"/>
            </svg>
          </button>
          <button class="header-action-btn" title="编辑标题">
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/>
              <path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>
            </svg>
          </button>
          <button class="header-action-btn" title="更多">
            <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor">
              <circle cx="12" cy="5" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="12" cy="19" r="2"/>
            </svg>
          </button>
        </div>
      </div>

      <!-- 消息列表 -->
      <div ref="chatContainer" class="messages-container">
        <div v-for="(msg, idx) in messages" :key="idx" class="message-wrapper">
          <!-- 用户消息 -->
          <div v-if="msg.role === 'user'" class="message-row user-row">
            <div class="message-content user-content">
              <!-- 编辑模式 -->
              <div v-if="editingMsgId === msg.id" class="edit-area">
                <el-input
                  v-model="editContent"
                  type="textarea"
                  :rows="3"
                  placeholder="请输入修改后的问题..."
                />
                <div class="edit-actions">
                  <el-button size="small" @click="cancelEdit">取消</el-button>
                  <el-button type="primary" size="small" @click="submitEdit(msg)">重新发送</el-button>
                </div>
              </div>
              <!-- 普通显示 -->
              <div v-else class="user-text">{{ msg.content }}</div>
            </div>
            <!-- 用户消息操作按钮（hover 显示） -->
            <div class="message-actions user-actions">
              <button class="action-btn" @click="startEdit(msg)" title="编辑">
                <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/>
                  <path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>
                </svg>
              </button>
              <button class="action-btn" @click="copyContent(msg.content)" title="复制">
                <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <rect x="9" y="9" width="13" height="13" rx="2" ry="2"/>
                  <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>
                </svg>
              </button>
            </div>
          </div>

          <!-- AI 消息 -->
          <div v-else class="message-row ai-row">
            <div class="ai-message-block">
              <div class="message-content ai-content">
                <div class="markdown-content" v-html="renderMarkdown(msg.content)"></div>
                <!-- 引用来源 -->
                <div v-if="msg.sources?.length" class="sources">
                  <div class="sources-title">引用来源</div>
                  <div v-for="(src, si) in msg.sources" :key="si" class="source-item">
                    {{ src.source || '未知来源' }}
                  </div>
                </div>
              </div>
              <!-- AI 消息操作栏（内容下方，hover 显示） -->
              <div class="ai-action-bar">
                <button class="action-btn" @click="copyContent(msg.content)" title="复制">
                  <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                    <rect x="9" y="9" width="13" height="13" rx="2" ry="2"/>
                    <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>
                  </svg>
                </button>
                <button class="action-btn" @click="regenerate(msg)" title="重新生成">
                  <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                    <polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/>
                  </svg>
                </button>
                <button
                  :class="['action-btn', { active: msg.feedback === 1 }]"
                  @click="handleFeedback(msg, 1)"
                  title="点赞"
                >
                  <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                    <path d="M14 9V5a3 3 0 0 0-3-3l-4 9v11h11.28a2 2 0 0 0 2-1.7l1.38-9a2 2 0 0 0-2-2.3zM7 22H4a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2h3"/>
                  </svg>
                </button>
                <button
                  :class="['action-btn', { active: msg.feedback === 0 }]"
                  @click="handleFeedback(msg, 0)"
                  title="点踩"
                >
                  <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                    <path d="M10 15v4a3 3 0 0 0 3 3l4-9V2H5.72a2 2 0 0 0-2 1.7l-1.38 9a2 2 0 0 0 2 2.3zm7-13h2.67A2.31 2.31 0 0 1 22 4v7a2.31 2.31 0 0 1-2.33 2H17"/>
                  </svg>
                </button>
              </div>
            </div>
          </div>
        </div>
        <el-empty v-if="messages.length === 0 && currentSession" description="开始提问吧" />
        <el-empty v-if="!currentSession" description="请先选择或创建会话" />
      </div>

      <!-- 快捷提问条 -->
      <div v-if="currentSession && !loading" class="quick-questions">
        <button
          v-for="q in quickQuestions"
          :key="q"
          class="quick-btn"
          @click="sendMessage(q)"
        >
          {{ q }}
        </button>
      </div>

      <!-- 免责声明（H3）：AI 回答仅供参考，不替代专业安全咨询 -->
      <div class="disclaimer-bar">
        AI 回答仅供参考，不能替代专业安全咨询
      </div>

      <!-- 输入区 -->
      <div class="input-area">
        <el-input
          v-model="input"
          placeholder="请输入安全问题..."
          :disabled="loading || !currentSession"
          @keyup.enter="sendMessage()"
        />
        <el-button
          type="primary"
          :loading="loading"
          :disabled="!currentSession"
          @click="sendMessage()"
        >
          发送
        </el-button>
      </div>
    </main>
  </div>
</template>

<style scoped>
.ai-chat-layout {
  display: flex;
  height: calc(100vh - 60px);
  background: #f5f5f5;
}

/* ========== 左侧会话列表 ========== */
.session-panel {
  width: 260px;
  background: #ffffff;
  border-right: 1px solid #e8e8e8;
  display: flex;
  flex-direction: column;
}
.session-header {
  padding: 16px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  border-bottom: 1px solid #e8e8e8;
}
.header-title {
  font-size: 15px;
  font-weight: 600;
  color: #1a1a1a;
}
.session-list {
  flex: 1;
  overflow-y: auto;
  padding: 8px 0;
}
.session-item {
  padding: 12px 16px;
  cursor: pointer;
  border-left: 3px solid transparent;
  transition: all 0.2s;
}
.session-item:hover {
  background: #f5f5f5;
}
.session-item.active {
  background: #e6f4ff;
  border-left-color: #1677ff;
}
.session-title {
  font-size: 14px;
  color: #1a1a1a;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  margin-bottom: 4px;
}
.session-time {
  font-size: 12px;
  color: #999;
}

/* ========== 右侧对话区 ========== */
.chat-panel {
  flex: 1;
  display: flex;
  flex-direction: column;
  background: #f5f5f5;
  min-width: 0;
}

/* 顶部标题栏 */
.chat-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 24px;
  background: #ffffff;
  border-bottom: 1px solid #e8e8e8;
}
.chat-header-title {
  font-size: 15px;
  font-weight: 600;
  color: #1a1a1a;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.chat-header-actions {
  display: flex;
  gap: 4px;
  flex-shrink: 0;
}
.header-action-btn {
  background: transparent;
  border: none;
  border-radius: 6px;
  padding: 6px;
  cursor: pointer;
  color: #666;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: all 0.2s;
}
.header-action-btn:hover {
  background: #f0f0f0;
  color: #1677ff;
}

/* 消息容器 */
.messages-container {
  flex: 1;
  overflow-y: auto;
  padding: 24px;
}
.message-wrapper {
  margin-bottom: 24px;
}

/* 消息行 */
.message-row {
  display: flex;
  align-items: flex-start;
  gap: 12px;
}
.user-row {
  flex-direction: row-reverse;
}
.ai-row {
  flex-direction: row;
}

/* 消息内容气泡 */
.message-content {
  max-width: 75%;
  padding: 12px 16px;
  border-radius: 12px;
  line-height: 1.7;
  font-size: 15px;
}

/* 用户消息 — 浅灰气泡，右对齐 */
.user-content {
  background: #f0f0f0;
  color: #1a1a1a;
  border-bottom-right-radius: 4px;
}
.user-text {
  line-height: 1.7;
  font-size: 15px;
  color: #1a1a1a;
  word-break: break-word;
}

/* AI 消息 — 无气泡背景，纯文本 */
.ai-content {
  background: transparent;
  color: #1a1a1a;
  padding: 0;
  max-width: 100%;
  box-shadow: none;
}

/* AI 消息整体块（内容 + 操作栏） */
.ai-message-block {
  max-width: 85%;
}

/* 编辑区域 */
.edit-area {
  width: 100%;
}
.edit-actions {
  margin-top: 8px;
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}

/* 用户消息操作按钮（hover 显示在气泡旁） */
.message-actions {
  display: flex;
  gap: 2px;
  opacity: 0;
  transition: opacity 0.2s;
}
.message-wrapper:hover .message-actions {
  opacity: 1;
}
.user-actions {
  align-items: flex-start;
  padding-top: 12px;
}

/* AI 消息操作栏（内容下方，hover 显示） */
.ai-action-bar {
  display: flex;
  gap: 2px;
  margin-top: 8px;
  opacity: 0;
  transition: opacity 0.2s;
}
.message-wrapper:hover .ai-action-bar {
  opacity: 1;
}

/* 操作按钮通用样式 */
.action-btn {
  background: transparent;
  border: none;
  border-radius: 6px;
  padding: 5px;
  cursor: pointer;
  color: #999;
  transition: all 0.2s;
  display: flex;
  align-items: center;
  justify-content: center;
}
.action-btn:hover {
  background: #e8e8e8;
  color: #1677ff;
}
.action-btn.active {
  color: #1677ff;
}

/* ========== Markdown 内容样式 ========== */
.markdown-content :deep(h1),
.markdown-content :deep(h2),
.markdown-content :deep(h3),
.markdown-content :deep(h4) {
  margin-top: 16px;
  margin-bottom: 8px;
  font-weight: 600;
  color: #1a1a1a;
}
.markdown-content :deep(h1) { font-size: 1.5em; }
.markdown-content :deep(h2) { font-size: 1.3em; }
.markdown-content :deep(h3) { font-size: 1.15em; }
.markdown-content :deep(h4) { font-size: 1em; }

.markdown-content :deep(p) {
  margin: 8px 0;
}

.markdown-content :deep(ul),
.markdown-content :deep(ol) {
  margin: 8px 0;
  padding-left: 24px;
}

.markdown-content :deep(li) {
  margin: 4px 0;
}

.markdown-content :deep(strong) {
  font-weight: 600;
  color: #1a1a1a;
}

.markdown-content :deep(code) {
  background: #f0f0f0;
  padding: 2px 6px;
  border-radius: 4px;
  font-size: 0.9em;
  font-family: 'Courier New', monospace;
}

.markdown-content :deep(pre) {
  background: #1e1e1e;
  color: #d4d4d4;
  padding: 14px 18px;
  border-radius: 8px;
  overflow-x: auto;
  margin: 12px 0;
}

.markdown-content :deep(pre code) {
  background: transparent;
  padding: 0;
  color: inherit;
}

.markdown-content :deep(blockquote) {
  border-left: 3px solid #1677ff;
  padding-left: 12px;
  margin: 12px 0;
  color: #666;
}

.markdown-content :deep(hr) {
  border: none;
  border-top: 1px solid #e8e8e8;
  margin: 16px 0;
}

.markdown-content :deep(table) {
  border-collapse: collapse;
  width: 100%;
  margin: 12px 0;
}

.markdown-content :deep(th),
.markdown-content :deep(td) {
  border: 1px solid #e8e8e8;
  padding: 8px 12px;
  text-align: left;
}

.markdown-content :deep(th) {
  background: #fafafa;
  font-weight: 600;
}

/* 引用来源 */
.sources {
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid #e8e8e8;
}
.sources-title {
  font-size: 12px;
  font-weight: 600;
  color: #999;
  margin-bottom: 6px;
}
.source-item {
  font-size: 12px;
  color: #999;
  margin-left: 8px;
  line-height: 1.5;
}

/* 免责声明条（H3） */
.disclaimer-bar {
  padding: 6px 24px;
  font-size: 12px;
  color: #b18904;
  background: #fdf6ec;
  border-top: 1px solid #faecd8;
  text-align: center;
}

/* 快捷提问条 */
.quick-questions {
  padding: 12px 24px;
  background: #ffffff;
  border-top: 1px solid #e8e8e8;
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.quick-btn {
  background: #fafafa;
  border: 1px solid #e8e8e8;
  border-radius: 20px;
  padding: 6px 14px;
  font-size: 13px;
  color: #555;
  cursor: pointer;
  transition: all 0.2s;
}
.quick-btn:hover {
  background: #e6f4ff;
  border-color: #1677ff;
  color: #1677ff;
}

/* 输入区 */
.input-area {
  padding: 16px 24px;
  display: flex;
  gap: 12px;
  background: #ffffff;
  border-top: 1px solid #e8e8e8;
}
</style>

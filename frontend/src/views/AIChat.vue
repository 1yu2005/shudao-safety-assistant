<!--
  AIChat.vue — AI 助手对话页
  功能：会话列表 + 对话区 + SSE 流式接收 + 快捷提问 + 点赞/踩
  交互：
    - 左侧会话列表，支持新建/切换/删除会话
    - 右侧对话区，消息气泡区分 user/assistant
    - SSE 流式接收，逐 token 增量渲染（打字机效果）
    - assistant 消息支持点赞/踩反馈
    - 底部快捷提问条，点击直接发起提问
  路由：/ai（需登录）
-->
<script setup lang="ts">
import { ref, nextTick, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import type { SessionItem, MessageItem } from '@/api/ai'
import { getSessions, createSession, getMessages, sendFeedback } from '@/api/ai'

// ---------- 状态 ----------
const sessions = ref<SessionItem[]>([])        // 会话列表
const currentSession = ref<SessionItem | null>(null)  // 当前会话
const messages = ref<MessageItem[]>([])        // 当前会话消息
const input = ref('')                          // 输入框内容
const loading = ref(false)                     // 是否正在生成
const chatContainer = ref<HTMLElement | null>(null) // 对话区滚动容器

// 快捷提问（安全领域高频问题，4.12.5 要求 4-6 条）
const quickQuestions = [
  '高处作业有哪些安全要求？',
  '电气作业的防护措施有哪些？',
  '消防安全管理的要点是什么？',
  '受限空间作业需要注意什么？',
  '施工现场常见隐患有哪些？',
]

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

// ---------- 发送消息（SSE 流式）----------
// SSE 端点需 POST + ReadableStream，axios 不支持，保留原生 fetch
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
    // 动态读取 token（避免静态读取后过期不更新）
    const token = localStorage.getItem('token')
    const res = await fetch(`/api/v1/ai/chat/${currentSession.value.id}`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${token}`,
      },
      body: JSON.stringify({ message: content }),
    })

    // 处理 401：Token 过期 → 清理登录态并跳转
    if (res.status === 401) {
      localStorage.removeItem('token')
      localStorage.removeItem('userInfo')
      ElMessage.error('登录已过期，请重新登录')
      window.location.href = '/login'
      return
    }

    // 用 ReadableStream 逐段解析 SSE 流
    const reader = res.body?.getReader()
    if (!reader) throw new Error('无法读取响应流')

    const decoder = new TextDecoder()
    let buffer = ''
    const lastMsg = messages.value[messages.value.length - 1]

    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })

      // 按 \n\n 切分 SSE 帧
      const frames = buffer.split('\n\n')
      buffer = frames.pop() || '' // 保留不完整帧

      for (const frame of frames) {
        const lines = frame.split('\n')
        const eventLine = lines.find((l) => l.startsWith('event: '))
        const dataLine = lines.find((l) => l.startsWith('data: '))
        if (!eventLine || !dataLine) continue
        const event = eventLine.slice(7).trim() // 去掉 "event: " 前缀
        const data = JSON.parse(dataLine.slice(6)) // 去掉 "data: " 前缀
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
    lastMsg.content += data.content // 增量拼接 token
    scrollToBottom()
  } else if (event === 'done') {
    lastMsg.id = data.message_id
    lastMsg.sources = data.sources // 挂载引用来源
  } else if (event === 'error') {
    lastMsg.content += `\n[生成失败] ${data.message}`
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
    <div class="session-panel">
      <div class="session-header">
        <span>会话列表</span>
        <el-button type="primary" size="small" @click="handleCreateSession">+ 新建</el-button>
      </div>
      <div class="session-list">
        <div
          v-for="s in sessions"
          :key="s.id"
          :class="['session-item', { active: currentSession?.id === s.id }]"
          @click="switchSession(s)"
        >
          <span class="session-title">{{ s.title }}</span>
          <span class="session-time">{{ new Date(s.updated_at).toLocaleDateString() }}</span>
        </div>
        <el-empty v-if="sessions.length === 0" description="暂无会话" />
      </div>
    </div>

    <!-- 右侧：对话区 -->
    <div class="chat-panel">
      <!-- 消息列表 -->
      <div ref="chatContainer" class="messages-container">
        <div v-for="(msg, idx) in messages" :key="idx" class="message-row">
          <div :class="['message-bubble', msg.role]">
            <div class="message-role">{{ msg.role === 'user' ? '你' : 'AI 助手' }}</div>
            <div class="message-content">{{ msg.content }}</div>
            <!-- 引用来源（仅 assistant 且有 sources 时展示） -->
            <div v-if="msg.role === 'assistant' && msg.sources?.length" class="sources">
              <div class="sources-title">引用来源：</div>
              <div v-for="(src, si) in msg.sources" :key="si" class="source-item">
                {{ src.source || '未知来源' }}
              </div>
            </div>
            <!-- 点赞/踩（仅 assistant 且有 id 时展示） -->
            <div v-if="msg.role === 'assistant' && msg.id" class="feedback-bar">
              <el-button
                :type="msg.feedback === 1 ? 'primary' : 'default'"
                size="small"
                :icon="msg.feedback === 1 ? '👍' : ''"
                text
                @click="handleFeedback(msg, 1)"
              >👍</el-button>
              <el-button
                :type="msg.feedback === 0 ? 'danger' : 'default'"
                size="small"
                text
                @click="handleFeedback(msg, 0)"
              >👎</el-button>
            </div>
          </div>
        </div>
        <el-empty v-if="messages.length === 0 && currentSession" description="开始提问吧" />
        <el-empty v-if="!currentSession" description="请先选择或创建会话" />
      </div>

      <!-- 快捷提问条 -->
      <div v-if="currentSession && !loading" class="quick-questions">
        <el-button
          v-for="q in quickQuestions"
          :key="q"
          size="small"
          round
          @click="sendMessage(q)"
        >
          {{ q }}
        </el-button>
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
    </div>
  </div>
</template>

<style scoped>
.ai-chat-layout {
  display: flex;
  height: calc(100vh - 60px); /* 减去顶栏高度 */
  border: 1px solid #eee;
}

/* 左侧会话列表 */
.session-panel {
  width: 240px;
  border-right: 1px solid #eee;
  display: flex;
  flex-direction: column;
}
.session-header {
  padding: 12px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  border-bottom: 1px solid #eee;
  font-weight: 600;
}
.session-list {
  flex: 1;
  overflow-y: auto;
}
.session-item {
  padding: 12px;
  cursor: pointer;
  border-bottom: 1px solid #f0f0f0;
}
.session-item:hover {
  background: #f5f7fa;
}
.session-item.active {
  background: #ecf5ff;
}
.session-title {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.session-time {
  font-size: 12px;
  color: #999;
}

/* 右侧对话区 */
.chat-panel {
  flex: 1;
  display: flex;
  flex-direction: column;
}
.messages-container {
  flex: 1;
  overflow-y: auto;
  padding: 16px;
  background: #fafafa;
}
.message-row {
  margin-bottom: 12px;
}
.message-bubble {
  max-width: 80%;
  padding: 10px 14px;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.05);
}
.message-bubble.user {
  margin-left: auto;
  background: #ecf5ff;
}
.message-role {
  font-size: 12px;
  color: #999;
  margin-bottom: 4px;
}
.message-content {
  white-space: pre-wrap;
  line-height: 1.6;
}
.sources {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px dashed #ddd;
  font-size: 12px;
  color: #666;
}
.sources-title {
  font-weight: 600;
  margin-bottom: 4px;
}
.source-item {
  margin-left: 8px;
}

/* 点赞/踩反馈栏 */
.feedback-bar {
  margin-top: 6px;
  display: flex;
  gap: 4px;
}
.feedback-bar .el-button {
  padding: 2px 6px;
  font-size: 14px;
}

/* 快捷提问条 */
.quick-questions {
  padding: 8px 16px;
  background: #f5f7fa;
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

/* 输入区 */
.input-area {
  padding: 12px 16px;
  display: flex;
  gap: 8px;
  border-top: 1px solid #eee;
}
</style>

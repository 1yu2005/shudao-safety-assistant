<!--
  NotificationBell.vue — 顶栏消息通知铃铛（E1）
  展示未读数量小红点；下拉展示最近 10 条通知，支持单条点击已读与全部已读。
-->
<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { fetchNotifications, fetchUnreadCount, markRead, markAllRead, deleteNotification, deleteAllNotifications } from '@/api/notifications'
import type { NotificationItem } from '@/api/notifications'

const unreadCount = ref(0)
const notifications = ref<NotificationItem[]>([])
const loading = ref(false)
let timer: number | undefined

async function loadUnread() {
  try {
    const res = await fetchUnreadCount()
    unreadCount.value = res.data.count
  } catch {
    // 网络异常不打断顶栏
  }
}

async function loadList() {
  loading.value = true
  try {
    const res = await fetchNotifications({ page: 1, page_size: 10 })
    notifications.value = res.data.items
  } catch {
    notifications.value = []
  } finally {
    loading.value = false
  }
}

async function handleRead(n: NotificationItem) {
  if (n.is_read) return
  try {
    await markRead(n.id)
    n.is_read = true
    unreadCount.value = Math.max(0, unreadCount.value - 1)
  } catch {
    // 忽略
  }
}

async function handleReadAll() {
  try {
    await markAllRead()
    notifications.value.forEach((n) => (n.is_read = true))
    unreadCount.value = 0
  } catch {
    // 忽略
  }
}

async function handleDelete(n: NotificationItem) {
  try {
    await deleteNotification(n.id)
    const idx = notifications.value.findIndex((x) => x.id === n.id)
    if (idx >= 0) notifications.value.splice(idx, 1)
    if (!n.is_read) unreadCount.value = Math.max(0, unreadCount.value - 1)
  } catch {
    ElMessage.error('删除失败')
  }
}

async function handleDeleteAll() {
  try {
    await ElMessageBox.confirm('确定清空全部通知？', '提示', {
      confirmButtonText: '确定',
      cancelButtonText: '取消',
      type: 'warning',
    })
    await deleteAllNotifications()
    notifications.value = []
    unreadCount.value = 0
    ElMessage.success('已清空')
  } catch {
    // 用户取消
  }
}

// 每 60s 轮询未读数（新增通知及时呈现）
onMounted(() => {
  loadUnread()
  loadList()
  timer = window.setInterval(loadUnread, 60_000)
})
onBeforeUnmount(() => {
  if (timer) window.clearInterval(timer)
})
</script>

<template>
  <el-popover
    placement="bottom-end"
    :width="340"
    trigger="click"
    @show="loadList"
  >
    <template #reference>
      <el-badge :value="unreadCount" :hidden="unreadCount === 0" :max="99" class="bell">
        <el-icon :size="20" style="cursor: pointer">
          <Bell />
        </el-icon>
      </el-badge>
    </template>

    <div class="notify-panel">
      <div class="notify-header">
        <span>消息通知</span>
        <span class="notify-actions">
          <el-link v-if="unreadCount > 0" type="primary" @click="handleReadAll">
            全部已读
          </el-link>
          <el-link v-if="notifications.length > 0" type="danger" @click="handleDeleteAll">
            清空
          </el-link>
        </span>
      </div>
      <el-scrollbar max-height="320px">
        <div v-if="notifications.length === 0 && !loading" class="empty">暂无通知</div>
        <div v-for="n in notifications" :key="n.id" class="notify-item" @click="handleRead(n)">
          <div class="notify-body">
            <div class="notify-title" :class="{ unread: !n.is_read }">
              <span v-if="!n.is_read" class="dot" />
              {{ n.title }}
            </div>
            <div class="notify-content">{{ n.content }}</div>
            <div class="notify-time">{{ n.created_at }}</div>
          </div>
          <el-icon class="delete-btn" @click.stop="handleDelete(n)">
            <Delete />
          </el-icon>
        </div>
      </el-scrollbar>
    </div>
  </el-popover>
</template>

<script lang="ts">
import { Bell, Delete } from '@element-plus/icons-vue'
export default { components: { Bell, Delete } }
</script>

<style scoped>
.bell {
  margin-right: 12px;
  vertical-align: middle;
}
.notify-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-weight: 600;
  margin-bottom: 8px;
}
.notify-actions {
  display: flex;
  gap: 12px;
}
.empty {
  color: #999;
  text-align: center;
  padding: 24px 0;
}
.notify-item {
  display: flex;
  align-items: flex-start;
  padding: 8px 4px;
  border-bottom: 1px solid #f2f2f2;
  cursor: pointer;
}
.notify-item:hover {
  background: #f7f9fc;
}
.notify-item:hover .delete-btn {
  opacity: 1;
}
.notify-body {
  flex: 1;
  min-width: 0;
}
.delete-btn {
  flex-shrink: 0;
  margin-left: 8px;
  margin-top: 2px;
  color: #999;
  opacity: 0;
  transition: opacity 0.2s;
  cursor: pointer;
}
.delete-btn:hover {
  color: #f56c6c;
}
.notify-title {
  font-size: 13px;
  color: #333;
}
.notify-title.unread {
  font-weight: 600;
  color: #409eff;
}
.dot {
  display: inline-block;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #f56c6c;
  margin-right: 4px;
  vertical-align: middle;
}
.notify-content {
  font-size: 12px;
  color: #666;
  margin-top: 2px;
}
.notify-time {
  font-size: 11px;
  color: #bbb;
  margin-top: 2px;
}
</style>

<!--
  Profile.vue — 个人中心（E2 个人中心界面）
  聚合：① 基本信息展示/编辑（B4） ② 修改密码（B3） ③ 最近消息通知（E1）
  路由：/profile（需登录）
-->
<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/store/auth'
import { updateProfile, changePassword, fetchMe } from '@/api/auth'
import { fetchNotifications, markRead } from '@/api/notifications'
import type { NotificationItem } from '@/api/notifications'

const authStore = useAuthStore()

// ---------- 基本信息（B4） ----------
const profileForm = ref({
  real_name: '',
  department: '',
  phone: '',
  email: '',
})
const savingProfile = ref(false)

function fillProfile() {
  const u = authStore.userInfo as any
  profileForm.value = {
    real_name: u?.real_name || '',
    department: u?.department || '',
    phone: u?.phone || '',
    email: u?.email || '',
  }
}

async function handleSaveProfile() {
  savingProfile.value = true
  try {
    await updateProfile({
      real_name: profileForm.value.real_name,
      department: profileForm.value.department,
      phone: profileForm.value.phone || undefined,
      email: profileForm.value.email || undefined,
    })
    // 刷新 store 中的用户信息，保持顶栏等全局展示一致
    const res = await fetchMe()
    authStore.userInfo = res.data
    localStorage.setItem('userInfo', JSON.stringify(res.data))
    ElMessage.success('个人信息已更新')
  } catch (e: any) {
    ElMessage.error('保存失败：' + e.message)
  } finally {
    savingProfile.value = false
  }
}

// ---------- 修改密码（B3） ----------
const pwdForm = ref({ old_password: '', new_password: '', confirm: '' })
const savingPwd = ref(false)

async function handleChangePassword() {
  if (!pwdForm.value.old_password || !pwdForm.value.new_password) {
    ElMessage.warning('请填写旧密码与新密码')
    return
  }
  if (pwdForm.value.new_password !== pwdForm.value.confirm) {
    ElMessage.warning('两次输入的新密码不一致')
    return
  }
  savingPwd.value = true
  try {
    await changePassword({
      old_password: pwdForm.value.old_password,
      new_password: pwdForm.value.new_password,
      confirm_password: pwdForm.value.confirm,
    })
    ElMessage.success('密码修改成功，下次登录请使用新密码')
    pwdForm.value = { old_password: '', new_password: '', confirm: '' }
  } catch (e: any) {
    ElMessage.error('修改失败：' + e.message)
  } finally {
    savingPwd.value = false
  }
}

// ---------- 消息通知（E1） ----------
const notifications = ref<NotificationItem[]>([])

async function loadNotifications() {
  try {
    const res = await fetchNotifications({ page: 1, page_size: 10 })
    notifications.value = res.data.items
  } catch {
    // 通知加载失败不阻塞页面
  }
}

async function handleRead(n: NotificationItem) {
  if (n.is_read) return
  try {
    await markRead(n.id)
    n.is_read = true
  } catch {
    // 忽略标记失败
  }
}

onMounted(() => {
  fillProfile()
  loadNotifications()
})
</script>

<template>
  <div class="profile-page">
    <el-row :gutter="16">
      <!-- 左侧：基本信息 + 修改密码 -->
      <el-col :span="12">
        <el-card header="基本信息">
          <el-form label-width="90px" label-position="left">
            <el-form-item label="用户名">
              <el-input :model-value="authStore.userInfo?.username" disabled />
            </el-form-item>
            <el-form-item label="角色">
              <el-tag type="primary">
                {{ authStore.userInfo?.role === 'admin' ? '管理员' : authStore.userInfo?.role === 'safety_officer' ? '安全员' : '员工' }}
              </el-tag>
            </el-form-item>
            <el-form-item label="真实姓名">
              <el-input v-model="profileForm.real_name" />
            </el-form-item>
            <el-form-item label="部门">
              <el-input v-model="profileForm.department" />
            </el-form-item>
            <el-form-item label="电话">
              <el-input v-model="profileForm.phone" />
            </el-form-item>
            <el-form-item label="邮箱">
              <el-input v-model="profileForm.email" />
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :loading="savingProfile" @click="handleSaveProfile">
                保存基本信息
              </el-button>
            </el-form-item>
          </el-form>
        </el-card>

        <el-card header="修改密码" style="margin-top: 16px">
          <el-form label-width="90px" label-position="left">
            <el-form-item label="旧密码">
              <el-input v-model="pwdForm.old_password" type="password" show-password />
            </el-form-item>
            <el-form-item label="新密码">
              <el-input v-model="pwdForm.new_password" type="password" show-password placeholder="至少 6 位" />
            </el-form-item>
            <el-form-item label="确认新密码">
              <el-input v-model="pwdForm.confirm" type="password" show-password />
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :loading="savingPwd" @click="handleChangePassword">
                修改密码
              </el-button>
            </el-form-item>
          </el-form>
        </el-card>
      </el-col>

      <!-- 右侧：最近消息通知（E1） -->
      <el-col :span="12">
        <el-card header="最近消息通知">
          <el-empty v-if="notifications.length === 0" description="暂无通知" />
          <el-timeline v-else>
            <el-timeline-item
              v-for="n in notifications"
              :key="n.id"
              :timestamp="n.created_at"
              :color="n.is_read ? '' : '#409EFF'"
              @click="handleRead(n)"
            >
              <div class="notify-item" :class="{ unread: !n.is_read }">
                <div class="notify-title">{{ n.title }}</div>
                <div class="notify-content">{{ n.content }}</div>
              </div>
            </el-timeline-item>
          </el-timeline>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
.profile-page {
  max-width: 1100px;
  margin: 0 auto;
}
.notify-item {
  cursor: pointer;
}
.notify-item.unread .notify-title {
  font-weight: 600;
  color: #409eff;
}
.notify-content {
  color: #666;
  font-size: 13px;
  margin-top: 4px;
}
</style>

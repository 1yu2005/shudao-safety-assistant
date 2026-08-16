<!--
  ResetPassword.vue — 重置密码（B2）
  携带 URL 中的一次性 token，输入新密码完成重置。
  路由：/reset-password?token=xxx（无需登录）
-->
<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { resetPassword } from '@/api/auth'

const route = useRoute()
const router = useRouter()
const token = ref('')
const newPassword = ref('')
const confirmPassword = ref('')
const loading = ref(false)

onMounted(() => {
  token.value = (route.query.token as string) || ''
  if (!token.value) {
    ElMessage.warning('缺少重置令牌，请重新申请')
  }
})

async function handleSubmit() {
  if (!token.value) {
    ElMessage.warning('重置令牌无效，请重新申请')
    return
  }
  if (newPassword.value.length < 6) {
    ElMessage.warning('新密码至少 6 位')
    return
  }
  if (newPassword.value !== confirmPassword.value) {
    ElMessage.warning('两次输入的新密码不一致')
    return
  }
  loading.value = true
  try {
    await resetPassword({
      token: token.value,
      new_password: newPassword.value,
      confirm_password: confirmPassword.value,
    })
    ElMessage.success('密码重置成功，请使用新密码登录')
    router.push('/login')
  } catch (e: any) {
    ElMessage.error(e.message || '重置失败，请重新申请')
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="reset-page">
    <el-card class="reset-card">
      <h2 class="title">重置密码</h2>
      <p class="subtitle">设置新的登录密码（至少 6 位）</p>
      <el-input
        v-model="newPassword"
        type="password"
        show-password
        placeholder="新密码"
        size="large"
      />
      <el-input
        v-model="confirmPassword"
        type="password"
        show-password
        placeholder="确认新密码"
        size="large"
        style="margin-top: 12px"
        @keyup.enter="handleSubmit"
      />
      <el-button
        type="primary"
        size="large"
        class="submit-btn"
        :loading="loading"
        @click="handleSubmit"
      >
        确认重置
      </el-button>
      <div class="footer">
        <el-link @click="router.push('/login')">返回登录</el-link>
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.reset-page {
  height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #f5f7fa;
}
.reset-card {
  width: 420px;
  padding: 12px 8px;
}
.title {
  text-align: center;
  margin: 8px 0;
}
.subtitle {
  color: #888;
  font-size: 13px;
  text-align: center;
  margin-bottom: 20px;
}
.submit-btn {
  width: 100%;
  margin-top: 16px;
}
.footer {
  margin-top: 16px;
  text-align: center;
}
</style>

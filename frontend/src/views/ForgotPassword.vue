<!--
  ForgotPassword.vue — 忘记密码（B2）
  输入用户名或邮箱申请重置令牌；演示环境下后端直接回传 reset_link，
  正式环境接入邮件通道后此链接改由邮件发送。
  路由：/forgot-password（无需登录）
-->
<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { forgotPassword } from '@/api/auth'

const router = useRouter()
const identifier = ref('')
const loading = ref(false)
const resetLink = ref('')

async function handleSubmit() {
  if (!identifier.value.trim()) {
    ElMessage.warning('请输入用户名或邮箱')
    return
  }
  loading.value = true
  try {
    const res = await forgotPassword(identifier.value.trim())
    // 演示环境：后端回传重置链接；点击后跳转重置页
    if (res.data?.reset_link) {
      resetLink.value = res.data.reset_link
    }
    ElMessage.success(res.message || '若账号存在，重置链接已生成')
  } catch (e: any) {
    ElMessage.error(e.message || '申请失败，请稍后重试')
  } finally {
    loading.value = false
  }
}

function goReset() {
  const token = new URL(resetLink.value).searchParams.get('token')
  if (token) router.push({ path: '/reset-password', query: { token } })
}
</script>

<template>
  <div class="forgot-page">
    <el-card class="forgot-card">
      <h2 class="title">找回密码</h2>
      <p class="subtitle">输入注册时的用户名或邮箱，系统将生成一次性重置链接</p>
      <el-input
        v-model="identifier"
        placeholder="用户名或邮箱"
        size="large"
        clearable
        @keyup.enter="handleSubmit"
      />
      <el-button
        type="primary"
        size="large"
        class="submit-btn"
        :loading="loading"
        @click="handleSubmit"
      >
        申请重置
      </el-button>
      <el-alert
        v-if="resetLink"
        type="success"
        :closable="false"
        style="margin-top: 16px"
      >
        <template #title>
          重置链接已生成（演示环境直接展示；正式环境将通过邮件发送）：
          <el-link type="primary" @click="goReset">前往重置密码 →</el-link>
        </template>
      </el-alert>
      <div class="footer">
        <el-link @click="router.push('/login')">返回登录</el-link>
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.forgot-page {
  height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #f5f7fa;
}
.forgot-card {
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

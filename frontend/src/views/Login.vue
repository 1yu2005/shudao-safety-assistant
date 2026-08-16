<!-- Login.vue — 登录页
  职责：用户输入用户名/密码并提交认证。
  要点：
    - 表单校验：用户名 3-50 字符、密码 6-128 字符（Element Plus FormRules）
    - loading 状态防止重复提交；登录失败不清空表单（减少重复输入）
    - 支持 Enter 键提交；成功后调用 authStore.login() 并按 redirect 参数跳转
    - 页面标题动态设置为「蜀道安全助手 - 登录」 -->
<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { User, Lock } from '@element-plus/icons-vue'
import { useAuthStore } from '@/store/auth'

const route = useRoute()
const authStore = useAuthStore()

const formRef = ref<FormInstance>()
const loading = ref(false)

const form = reactive({
  username: '',
  password: '',
})

const rules: FormRules = {
  username: [
    { required: true, message: '请输入用户名', trigger: 'blur' },
    { min: 3, max: 50, message: '用户名长度 3-50 字符', trigger: 'blur' },
  ],
  password: [
    { required: true, message: '请输入密码', trigger: 'blur' },
    { min: 6, max: 128, message: '密码长度 6-128 字符', trigger: 'blur' },
  ],
}

onMounted(() => {
  document.title = '蜀道安全助手 - 登录'
})

async function handleLogin() {
  if (!formRef.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  loading.value = true
  try {
    await authStore.login(
      form.username,
      form.password,
      (route.query.redirect as string) || undefined,
    )
    ElMessage.success('登录成功')
  } catch (error: any) {
    // 后端业务错误已在 request.ts 拦截器弹出，这里兜底
    ElMessage.error(error.message || '登录失败')
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login-container">
    <!-- 品牌化背景：深空蓝渐变 + 山峦线条（低透明装饰） -->
    <img
      src="@/assets/shudao-mountain.svg"
      alt=""
      aria-hidden="true"
      class="login-bg-art"
    />
    <el-card class="login-card">
      <div class="login-brand">
        <img src="@/assets/hero.png" alt="Logo" class="login-logo" />
        <h1 class="login-title">蜀道安全助手</h1>
        <p class="login-slogan">安全生产隐患管理平台</p>
      </div>
      <el-form
        ref="formRef"
        :model="form"
        :rules="rules"
        class="login-form"
        @keyup.enter="handleLogin"
      >
        <el-form-item prop="username">
          <el-input
            v-model="form.username"
            placeholder="用户名"
            :prefix-icon="User"
            size="large"
          />
        </el-form-item>
        <el-form-item prop="password">
          <el-input
            v-model="form.password"
            type="password"
            placeholder="密码"
            :prefix-icon="Lock"
            size="large"
            show-password
          />
        </el-form-item>
        <el-form-item>
          <!-- 核心 CTA：琥珀底 + 深空蓝字（对比度 7.1:1），44px 高度满足触控 -->
          <el-button
            size="large"
            :loading="loading"
            class="login-btn"
            @click="handleLogin"
          >
            登 录
          </el-button>
        </el-form-item>
      </el-form>
      <div class="login-footer">
        <span class="login-tip">没有账号？</span>
        <el-link type="primary" @click="$router.push('/register')">立即注册</el-link>
        <el-divider direction="vertical" />
        <!-- B2：忘记密码入口 -->
        <el-link type="primary" @click="$router.push('/forgot-password')">忘记密码</el-link>
      </div>
      <p class="login-brand-slogan">蜀道虽险，安全有道</p>
    </el-card>
  </div>
</template>

<style scoped>
.login-container {
  position: relative;
  height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #1a2a3a 0%, #1f5e8a 100%);
  overflow: hidden;
}
.login-bg-art {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
  opacity: 0.18;
  pointer-events: none;
}
.login-card {
  position: relative;
  width: 420px;
  padding: 20px;
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-card-hover);
}
.login-brand {
  text-align: center;
  margin-bottom: 24px;
}
.login-logo {
  width: 64px;
  height: 64px;
}
.login-title {
  margin: 8px 0 4px;
  font-size: 22px;
  color: var(--color-text-main);
}
.login-slogan {
  margin: 0;
  color: var(--color-text-regular);
  font-size: 14px;
}
.login-btn {
  width: 100%;
  height: 44px;
  background: var(--color-accent);
  border: none;
  color: var(--color-nav);
  font-weight: 600;
  letter-spacing: 4px;
  transition: background var(--duration-base) ease-out,
    box-shadow var(--duration-base) ease-out;
}
.login-btn:hover {
  background: var(--color-accent-hover);
  box-shadow: 0 4px 12px rgba(245, 166, 35, 0.4);
  color: var(--color-nav);
}
.login-btn:active {
  background: var(--color-accent-deep);
  color: var(--color-nav);
}
.login-footer {
  text-align: center;
  margin-top: 8px;
}
.login-tip {
  color: var(--color-text-regular);
  font-size: 14px;
  margin-right: 4px;
}
.login-brand-slogan {
  margin: 20px 0 0;
  text-align: center;
  color: var(--color-text-secondary);
  font-size: var(--font-caption);
}
</style>

// store/auth.ts — 认证状态管理（Pinia setup store）
// 职责：集中管理登录态（token + 当前用户信息），并在 localStorage 持久化：
//   login()          调用后端 /auth/login，成功后保存 token/userInfo 并跳转页面
//   logout()         调用后端 /auth/logout 注销服务端，随后清理本地登录态并回登录页
//   fetchUserInfo()  调用后端 /auth/me 刷新用户信息（页面刷新后恢复登录状态）
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { get, post } from '@/api/request'
import router from '@/router'

interface UserInfo {
  id: number
  username: string
  real_name: string
  role: string
  department: string | null
}

export const useAuthStore = defineStore('auth', () => {
  // ---- state ----
  // 初始化时从 localStorage 回填，保证页面刷新后登录态不丢失
  const token = ref<string>(localStorage.getItem('token') || '')
  const userInfo = ref<UserInfo | null>(
    JSON.parse(localStorage.getItem('userInfo') || 'null'),
  )

  // ---- getter ----
  // 是否已登录：仅以 token 是否存在作为判据
  const isLoggedIn = computed(() => !!token.value)

  // ---- actions ----
  // 登录：redirect 为路由守卫记录的原目标路径，登录成功后跳回
  async function login(username: string, password: string, redirect?: string) {
    const res = await post<any>('/auth/login', { username, password })
    token.value = res.data.access_token
    userInfo.value = res.data.user
    localStorage.setItem('token', token.value)
    localStorage.setItem('userInfo', JSON.stringify(userInfo.value))
    router.push(redirect || '/')
  }

  // 注册（B1）：后端注册即登录（审批关闭时）；启用审批（D9）时不返回 token，
  // 仅提示「等待管理员审批」，不自动登录
  async function register(payload: {
    username: string
    password: string
    real_name: string
    department?: string
    phone?: string
    email?: string
  }) {
    const res = await post<any>('/auth/register', payload)
    if (res.data?.access_token) {
      token.value = res.data.access_token
      userInfo.value = res.data.user
      localStorage.setItem('token', token.value)
      localStorage.setItem('userInfo', JSON.stringify(userInfo.value))
    }
    // 返回响应数据，由调用方根据是否有 access_token 决定跳转逻辑
    return res.data
  }

  // 退出登录：先通知后端将 Token 加入黑名单，finally 保证本地状态必被清理
  async function logout() {
    try {
      await post('/auth/logout')
    } finally {
      token.value = ''
      userInfo.value = null
      localStorage.removeItem('token')
      localStorage.removeItem('userInfo')
      router.push('/login')
    }
  }

  // 获取当前用户信息（供刷新页面后恢复 / 顶栏展示）
  async function fetchUserInfo() {
    const res = await get<any>('/auth/me')
    userInfo.value = res.data
    localStorage.setItem('userInfo', JSON.stringify(userInfo.value))
  }

  return { token, userInfo, isLoggedIn, login, register, logout, fetchUserInfo }
})

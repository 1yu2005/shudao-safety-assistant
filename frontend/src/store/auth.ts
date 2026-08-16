// store/auth.ts — 认证状态管理（Pinia setup store）
// 职责：集中管理当前登录用户信息，并在 localStorage 持久化登录态（access/refresh/userInfo）。
//   login()          调用后端 /auth/login，成功后持久化 token/refreshToken/userInfo 并跳转页面
//   register()       调用后端 /auth/register（审批关闭时注册即登录）
//   logout()         调用后端 /auth/logout 撤销服务端会话，随后清理本地登录态
import { defineStore } from 'pinia'
import { ref } from 'vue'
import { post } from '@/api/request'
import router from '@/router'

interface UserInfo {
  id: number
  username: string
  real_name: string
  role: string
  department: string | null
}

// 统一保存登录态（access/refresh/userInfo），供 login/register 复用
function saveAuth(data: any) {
  localStorage.setItem('token', data.access_token)
  if (data.refresh_token) {
    localStorage.setItem('refreshToken', data.refresh_token)
  }
  localStorage.setItem('userInfo', JSON.stringify(data.user))
}

export const useAuthStore = defineStore('auth', () => {
  // 初始化时从 localStorage 回填，保证页面刷新后登录态不丢失
  const userInfo = ref<UserInfo | null>(
    JSON.parse(localStorage.getItem('userInfo') || 'null'),
  )

  // 登录：redirect 为路由守卫记录的原目标路径，登录成功后跳回
  async function login(username: string, password: string, redirect?: string) {
    const res = await post<any>('/auth/login', { username, password })
    saveAuth(res.data)
    userInfo.value = res.data.user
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
      saveAuth(res.data)
      userInfo.value = res.data.user
    }
    // 返回响应数据，由调用方根据是否有 access_token 决定跳转逻辑
    return res.data
  }

  // 退出登录：通知后端撤销 access（黑名单）+ 该用户全部 refresh；finally 保证本地状态必被清理
  async function logout() {
    try {
      await post('/auth/logout')
    } finally {
      userInfo.value = null
      localStorage.removeItem('token')
      localStorage.removeItem('refreshToken')
      localStorage.removeItem('userInfo')
      router.push('/login')
    }
  }

  return { userInfo, login, register, logout }
})

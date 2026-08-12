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
  const token = ref<string>(localStorage.getItem('token') || '')
  const userInfo = ref<UserInfo | null>(
    JSON.parse(localStorage.getItem('userInfo') || 'null'),
  )

  // ---- getter ----
  const isLoggedIn = computed(() => !!token.value)

  // ---- actions ----
  async function login(username: string, password: string, redirect?: string) {
    const res = await post<any>('/auth/login', { username, password })
    token.value = res.data.access_token
    userInfo.value = res.data.user
    localStorage.setItem('token', token.value)
    localStorage.setItem('userInfo', JSON.stringify(userInfo.value))
    router.push(redirect || '/')
  }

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

  async function fetchUserInfo() {
    const res = await get<any>('/auth/me')
    userInfo.value = res.data
    localStorage.setItem('userInfo', JSON.stringify(userInfo.value))
  }

  return { token, userInfo, isLoggedIn, login, logout, fetchUserInfo }
})

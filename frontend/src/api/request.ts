// request.ts — Axios 请求封装（统一请求层）
// 职责：
//   1. 基础配置：baseURL=/api/v1（开发环境由 Vite 代理转发到后端 8000），超时 15s
//   2. 请求拦截器：自动从 localStorage 读取 token 并附加 Authorization: Bearer <token>
//   3. 响应拦截器：解包后端统一响应信封 {code, message, data}
//        - code !== 0 → 弹错误提示并 reject
//        - 登录接口 401 → 透传「用户名或密码错误」给调用方展示
//        - 其他接口 401 → 判定会话过期，清理登录态并跳回登录页
//   4. 导出便捷方法 get/post/put/del，返回已解包的 ApiResponse<T>
import axios, { type AxiosInstance } from 'axios'
import { ElMessage } from 'element-plus'

// 后端统一响应结构：{ code: 业务码, message: 提示信息, data: 数据 }
export interface ApiResponse<T = any> {
  code: number
  message: string
  data: T
}

const request: AxiosInstance = axios.create({
  baseURL: '/api/v1',
  timeout: 15000,
})

// 请求拦截器：附加 Token
request.interceptors.request.use((config) => {
  const token = localStorage.getItem('token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// 响应拦截器
request.interceptors.response.use(
  (response) => {
    // 二进制流（如 PPT 下载）直接透传整个 AxiosResponse，不做业务解包
    if (response.config.responseType === 'blob') {
      return response
    }
    const res = response.data as ApiResponse
    if (res.code !== 0) {
      // 业务失败：统一弹错误提示并 reject，交由调用方 catch 处理
      ElMessage.error(res.message || '请求失败')
      return Promise.reject(new Error(res.message || '请求失败'))
    }
    // 解包：直接返回 response.data（即 {code, message, data}），而非整个 AxiosResponse
    return response.data
  },
  (error) => {
    const status = error.response?.status
    const url = error.config?.url || ''
    if (status === 401 && url.includes('/auth/login')) {
      // 登录接口 401 = 用户名或密码错误，交由调用方（Login.vue）展示
      return Promise.reject(
        new Error(error.response?.data?.message || '用户名或密码错误'),
      )
    }
    if (status === 401) {
      // 其他接口 401：Token 失效/已登出 → 清理本地登录态并强制回登录页
      localStorage.removeItem('token')
      localStorage.removeItem('userInfo')
      ElMessage.error('登录已过期，请重新登录')
      window.location.href = '/login'
    } else {
      ElMessage.error(error.message || '网络错误，请检查后端服务')
    }
    return Promise.reject(error)
  },
)

export default request

// 便捷方法：返回后端统一响应体 {code, message, data}
export function get<T = any>(url: string, params?: any): Promise<ApiResponse<T>> {
  return request.get(url, { params }) as unknown as Promise<ApiResponse<T>>
}
export function post<T = any>(url: string, data?: any): Promise<ApiResponse<T>> {
  return request.post(url, data) as unknown as Promise<ApiResponse<T>>
}
export function put<T = any>(url: string, data?: any): Promise<ApiResponse<T>> {
  return request.put(url, data) as unknown as Promise<ApiResponse<T>>
}
export function del<T = any>(url: string): Promise<ApiResponse<T>> {
  return request.delete(url) as unknown as Promise<ApiResponse<T>>
}

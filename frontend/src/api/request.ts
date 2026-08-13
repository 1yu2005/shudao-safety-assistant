import axios, { type AxiosInstance } from 'axios'
import { ElMessage } from 'element-plus'

// 后端统一响应结构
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
    const res = response.data as ApiResponse
    if (res.code !== 0) {
      ElMessage.error(res.message || '请求失败')
      return Promise.reject(new Error(res.message || '请求失败'))
    }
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

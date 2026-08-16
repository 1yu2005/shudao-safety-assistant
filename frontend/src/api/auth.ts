// api/auth.ts — 认证/账户相关 API 封装
// 登录/注册/登出/拉取用户信息 在 store/auth.ts 中直接调用 request，
// 本文件补充：修改个人信息（B4）/ 修改密码（B3）/ 忘记-重置密码（B2）
import { get, post, put } from '@/api/request'

// B4：修改个人资料（真实姓名/部门/电话/邮箱）→ 后端 PUT /auth/me
export function updateProfile(payload: {
  real_name?: string
  department?: string
  phone?: string
  email?: string
}) {
  return put<any>('/auth/me', payload)
}

// B3：修改密码（旧密码校验 + 新密码）→ 后端 PUT /auth/me/password
// 后端 ChangePasswordRequest 要求 confirm_password 与 new_password 一致，否则 422
export function changePassword(payload: {
  old_password: string
  new_password: string
  confirm_password: string
}) {
  return put<any>('/auth/me/password', payload)
}

// B2 忘记密码（步骤一）：通过用户名或邮箱申请一次性重置令牌，后端直接回传 reset_link
export function forgotPassword(identifier: string) {
  return post<any>('/auth/forgot-password', { identifier })
}

// B2：重置密码（携带一次性 token 与新密码）
export function resetPassword(payload: {
  token: string
  new_password: string
  confirm_password: string
}) {
  return post<any>('/auth/reset-password', payload)
}

// 供个人中心下拉刷新用户信息使用
export function fetchMe() {
  return get<any>('/auth/me')
}

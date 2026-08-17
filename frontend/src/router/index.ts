// router/index.ts — 前端路由配置
// 职责：声明全部页面路由，并通过全局前置守卫 beforeEach 做登录鉴权：
//   ① 访问需要登录（meta.requiresAuth）的页面但无 token → 重定向 /login 并携带 redirect 参数
//   ② 已登录用户访问 /login → 自动跳转主页 /
// 路由表：
//   /login            登录页（无需鉴权）
//   /register         注册页（无需鉴权，B1）
//   /                 主页布局 MainLayout（需鉴权），默认重定向到 /dashboard
//     /dashboard      数据看板（Day 5 阶段二：5.2）
//     /hazards        隐患列表
//     /hazards/:id    隐患详情
//     /recognition    隐患识别（图片上传 + YOLO 检测）
//     /ai             AI 助手（SSE 流式对话）
//     /ppt            PPT 工坊
import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/Login.vue'),
    meta: { requiresAuth: false },
  },
  {
    path: '/register',
    name: 'Register',
    component: () => import('@/views/Register.vue'),
    meta: { requiresAuth: false },
  },
  // 忘记/重置密码（B2）：无需登录
  {
    path: '/forgot-password',
    name: 'ForgotPassword',
    component: () => import('@/views/ForgotPassword.vue'),
    meta: { requiresAuth: false },
  },
  {
    path: '/reset-password',
    name: 'ResetPassword',
    component: () => import('@/views/ResetPassword.vue'),
    meta: { requiresAuth: false },
  },
  {
    path: '/',
    component: () => import('@/layouts/MainLayout.vue'),
    redirect: '/dashboard',
    meta: { requiresAuth: true },
    children: [
      { path: 'dashboard', name: 'Dashboard', component: () => import('@/views/Dashboard.vue'), meta: { requiresAuth: true } },
      { path: 'hazards', name: 'HazardList', component: () => import('@/views/HazardList.vue'), meta: { requiresAuth: true } },
      { path: 'hazards/:id', name: 'HazardDetail', component: () => import('@/views/HazardDetail.vue'), meta: { requiresAuth: true } },
      { path: 'recognition', name: 'HazardRecognition', component: () => import('@/views/HazardRecognition.vue'), meta: { requiresAuth: true } },
      { path: 'ai', name: 'AIChat', component: () => import('@/views/AIChat.vue'), meta: { requiresAuth: true } },
      { path: 'ppt', name: 'PptWorkshop', component: () => import('@/views/PptWorkshop.vue'), meta: { requiresAuth: true } },
      // 个人中心（E2）
      { path: 'profile', name: 'Profile', component: () => import('@/views/Profile.vue'), meta: { requiresAuth: true, title: '个人中心' } },
    ],
  },
  // 知识库原文查看（来源跳转，独立全屏页，需登录）
  {
    path: '/source',
    name: 'SourceView',
    component: () => import('@/views/SourceView.vue'),
    meta: { requiresAuth: true, title: '知识库原文' },
  },
  // 分享回答公开只读页（阶段三，无需登录）
  {
    path: '/share/:token',
    name: 'ShareView',
    component: () => import('@/views/ShareView.vue'),
    meta: { requiresAuth: false, title: '分享的回答' },
  },
  // 管理员页面（仅 admin 角色可访问，守卫 meta.roles 校验）
  {
    path: '/admin/users',
    name: 'UserManage',
    component: () => import('@/views/admin/UserManage.vue'),
    meta: { requiresAuth: true, roles: ['admin'], title: '用户管理' },
  },
  // 管理员控制台（E3）
  {
    path: '/admin/console',
    name: 'AdminConsole',
    component: () => import('@/views/admin/Console.vue'),
    meta: { requiresAuth: true, roles: ['admin'], title: '控制台' },
  },
  // 知识库管理（E4）
  {
    path: '/admin/kb',
    name: 'KbManage',
    component: () => import('@/views/admin/KbManage.vue'),
    meta: { requiresAuth: true, roles: ['admin'], title: '知识库管理' },
  },
  // PPT 模板管理（E5）
  {
    path: '/admin/ppt-templates',
    name: 'PptTemplates',
    component: () => import('@/views/admin/PptTemplates.vue'),
    meta: { requiresAuth: true, roles: ['admin'], title: 'PPT 模板管理' },
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

// 全局前置守卫：基于 localStorage 中的 token 判断登录态；meta.roles 做角色鉴权
router.beforeEach((to, _from, next) => {
  const token = localStorage.getItem('token')
  if (to.meta.requiresAuth && !token) {
    // 未登录访问受限页面 → 去登录页，并记录原始目标以便登录后跳回
    next({ path: '/login', query: { redirect: to.fullPath } })
  } else if ((to.path === '/login' || to.path === '/register') && token) {
    // 已登录访问登录/注册页 → 直接进主页
    next('/')
  } else if (to.meta.roles && token) {
    // 角色受限页面（如 /admin/users）：非指定角色跳回看板
    const userInfo = JSON.parse(localStorage.getItem('userInfo') || 'null')
    const allowed = (to.meta.roles as string[]).includes(userInfo?.role)
    if (allowed) {
      next()
    } else {
      next('/dashboard')
    }
  } else {
    next()
  }
})

export default router

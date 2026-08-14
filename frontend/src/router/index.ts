// router/index.ts — 前端路由配置
// 职责：声明全部页面路由，并通过全局前置守卫 beforeEach 做登录鉴权：
//   ① 访问需要登录（meta.requiresAuth）的页面但无 token → 重定向 /login 并携带 redirect 参数
//   ② 已登录用户访问 /login → 自动跳转主页 /
// 路由表：
//   /login            登录页（无需鉴权）
//   /                 主页布局 MainLayout（需鉴权），默认重定向到 /hazards
//     /hazards        隐患列表（占位，Day 3-4 开发）
//     /hazards/:id    隐患详情（占位，Day 4 开发）
//     /ai             AI 助手（占位，Day 4-5 开发）
//     /ppt            PPT 工坊（占位，Day 5 开发）
import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/Login.vue'),
    meta: { requiresAuth: false },
  },
  {
    path: '/',
    component: () => import('@/layouts/MainLayout.vue'),
    redirect: '/hazards',
    meta: { requiresAuth: true },
    children: [
      { path: 'hazards', name: 'HazardList', component: () => import('@/views/HazardList.vue'), meta: { requiresAuth: true } },
      { path: 'hazards/:id', name: 'HazardDetail', component: () => import('@/views/HazardDetail.vue'), meta: { requiresAuth: true } },
      { path: 'recognition', name: 'HazardRecognition', component: () => import('@/views/HazardRecognition.vue'), meta: { requiresAuth: true } },
      { path: 'ai', name: 'AIChat', component: () => import('@/views/AIChat.vue'), meta: { requiresAuth: true } },
      { path: 'ppt', name: 'PptWorkshop', component: () => import('@/views/PptWorkshop.vue'), meta: { requiresAuth: true } },
    ],
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

// 全局前置守卫：基于 localStorage 中的 token 判断登录态
router.beforeEach((to, _from, next) => {
  const token = localStorage.getItem('token')
  if (to.meta.requiresAuth && !token) {
    // 未登录访问受限页面 → 去登录页，并记录原始目标以便登录后跳回
    next({ path: '/login', query: { redirect: to.fullPath } })
  } else if (to.path === '/login' && token) {
    // 已登录访问登录页 → 直接进主页
    next('/')
  } else {
    next()
  }
})

export default router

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
      { path: 'ai', name: 'AIChat', component: () => import('@/views/AIChat.vue'), meta: { requiresAuth: true } },
      { path: 'ppt', name: 'PptWorkshop', component: () => import('@/views/PptWorkshop.vue'), meta: { requiresAuth: true } },
    ],
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach((to, _from, next) => {
  const token = localStorage.getItem('token')
  if (to.meta.requiresAuth && !token) {
    next({ path: '/login', query: { redirect: to.fullPath } })
  } else if (to.path === '/login' && token) {
    next('/')
  } else {
    next()
  }
})

export default router

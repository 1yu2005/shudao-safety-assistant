// main.ts — 前端应用入口
// 职责：创建 Vue 应用实例，依次挂载 Pinia（状态管理）、Vue Router（路由）、
// Element Plus（UI 组件库），最后挂载到 index.html 中的 #app 根节点。
import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
// UI 优化：设计令牌 → Element Plus 主题覆盖 → 业务全局样式（顺序不可颠倒）
import '@/styles/tokens.css'
import '@/styles/element-theme.css'
import '@/styles/global.css'
import App from './App.vue'
import router from './router'

const app = createApp(App)
app.use(createPinia()) // 状态管理：authStore 等 setup store
app.use(router) // 路由：含登录页守卫逻辑
app.use(ElementPlus) // UI 组件库：el-card / el-form / el-input 等
app.mount('#app')

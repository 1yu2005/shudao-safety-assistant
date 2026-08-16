<!--
  MainLayout.vue — 登录后主页布局（UI 优化批次 3）
  结构：左侧深色导航（Logo + 线性图标 + hover 指示条 + ≤1024px 折叠）+ 右侧顶栏（快捷入口 / 通知 / 用户）+ 内容区
  退出：调用 authStore.logout() 注销 Token 并跳回登录页。
-->
<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/store/auth'
import {
  ArrowDown,
  Camera,
  ChatDotRound,
  DataLine,
  Document,
  FolderOpened,
  Grid,
  Monitor,
  Plus,
  User,
  UserFilled,
  Warning,
} from '@element-plus/icons-vue'
import NotificationBell from '@/components/NotificationBell.vue'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()

// 响应式折叠：≤1024px 自动折叠为图标栏
const isCollapse = ref(false)
const COLLAPSE_BREAKPOINT = 1024

function handleResize() {
  isCollapse.value = window.innerWidth <= COLLAPSE_BREAKPOINT
}

onMounted(() => {
  handleResize()
  window.addEventListener('resize', handleResize)
})
onUnmounted(() => window.removeEventListener('resize', handleResize))

function handleLogout() {
  authStore.logout()
}

// E2：跳转个人中心
function goProfile() {
  router.push('/profile')
}

// 快捷入口：+ 新建隐患（跳隐患列表页并自动打开上报弹窗）
function goCreateHazard() {
  router.push('/hazards?report=1')
}
</script>

<template>
  <el-container class="main-layout">
    <!-- 左侧导航：深空蓝底 + Logo + 线性图标 + hover 琥珀指示条 -->
    <el-aside :width="isCollapse ? '64px' : '200px'" class="main-aside">
      <div class="aside-logo">
        <img src="@/assets/hero.png" alt="Logo" class="aside-logo-img" />
        <span v-show="!isCollapse" class="aside-logo-text">蜀道安全助手</span>
      </div>
      <el-menu
        :default-active="route.path"
        :collapse="isCollapse"
        :collapse-transition="false"
        router
        class="main-menu"
      >
        <el-menu-item index="/dashboard">
          <el-icon><DataLine /></el-icon><template #title>数据看板</template>
        </el-menu-item>
        <el-menu-item index="/hazards">
          <el-icon><Warning /></el-icon><template #title>隐患管理</template>
        </el-menu-item>
        <el-menu-item index="/recognition">
          <el-icon><Camera /></el-icon><template #title>隐患识别</template>
        </el-menu-item>
        <el-menu-item index="/ai">
          <el-icon><ChatDotRound /></el-icon><template #title>AI 助手</template>
        </el-menu-item>
        <el-menu-item index="/ppt">
          <el-icon><Document /></el-icon><template #title>PPT 工坊</template>
        </el-menu-item>
        <!-- 管理员菜单（仅 admin 角色可见）：控制台 / 用户管理 / 知识库 / PPT 模板 -->
        <template v-if="authStore.userInfo?.role === 'admin'">
          <el-menu-item index="/admin/console">
            <el-icon><Monitor /></el-icon><template #title>控制台</template>
          </el-menu-item>
          <el-menu-item index="/admin/users">
            <el-icon><UserFilled /></el-icon><template #title>用户管理</template>
          </el-menu-item>
          <el-menu-item index="/admin/kb">
            <el-icon><FolderOpened /></el-icon><template #title>知识库管理</template>
          </el-menu-item>
          <el-menu-item index="/admin/ppt-templates">
            <el-icon><Grid /></el-icon><template #title>PPT 模板管理</template>
          </el-menu-item>
        </template>
      </el-menu>
    </el-aside>
    <el-container>
      <!-- 顶栏：左侧项目标题，右侧快捷入口 + 通知铃铛 + 用户下拉 -->
      <el-header class="main-header">
        <span class="title">蜀道安全助手</span>
        <div class="user-area">
          <!-- 快捷入口：+ 新建隐患（琥珀色强调，全角色可见） -->
          <el-button class="quick-create" @click="goCreateHazard">
            <el-icon class="quick-create-icon"><Plus /></el-icon>
            <span v-show="!isCollapse">新建隐患</span>
          </el-button>
          <NotificationBell />
          <el-dropdown @command="(cmd: string) => cmd === 'profile' ? goProfile() : handleLogout()">
            <span class="username">
              <el-avatar :size="28" class="user-avatar">
                {{ (authStore.userInfo?.real_name || authStore.userInfo?.username || '?').charAt(0) }}
              </el-avatar>
              <span class="username-text">
                {{ authStore.userInfo?.real_name || authStore.userInfo?.username }}
              </span>
              <el-icon><ArrowDown /></el-icon>
            </span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="profile">
                  <el-icon><User /></el-icon>个人中心
                </el-dropdown-item>
                <el-dropdown-item command="logout" divided>退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </el-header>
      <!-- 内容区：渲染当前路由对应的子页面 -->
      <el-main class="main-content">
        <router-view />
      </el-main>
    </el-container>
  </el-container>
</template>

<style scoped>
.main-layout {
  height: 100vh;
}

/* ---- 左侧导航 ---- */
.main-aside {
  background: var(--color-nav);
  transition: width var(--duration-base) ease-out;
  overflow: hidden;
}
.aside-logo {
  display: flex;
  align-items: center;
  gap: 10px;
  height: 56px;
  padding: 0 16px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
  overflow: hidden;
  white-space: nowrap;
}
.aside-logo-img {
  width: 32px;
  height: 32px;
  flex-shrink: 0;
}
.aside-logo-text {
  color: #ffffff;
  font-size: 16px;
  font-weight: 600;
}
.main-menu {
  height: calc(100% - 56px);
  border-right: none;
  background: transparent;
  --el-menu-bg-color: transparent;
  --el-menu-text-color: rgba(255, 255, 255, 0.72);
  --el-menu-hover-bg-color: rgba(255, 255, 255, 0.08);
  --el-menu-active-color: #ffffff;
}
/* 菜单项：左侧琥珀指示条（hover/选中过渡） */
.main-menu :deep(.el-menu-item) {
  position: relative;
  height: 48px;
  border-left: 3px solid transparent;
  transition: background var(--duration-base) ease-out,
    border-color var(--duration-base) ease-out,
    color var(--duration-base) ease-out;
}
.main-menu :deep(.el-menu-item:hover) {
  border-left-color: var(--color-accent);
}
.main-menu :deep(.el-menu-item.is-active) {
  background: var(--color-primary);
  border-left-color: var(--color-accent);
}
.main-menu :deep(.el-menu-item.is-active:hover) {
  border-left-color: var(--color-accent);
}

/* ---- 顶栏 ---- */
.main-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: var(--color-card);
  border-bottom: 1px solid var(--color-border);
}
.title {
  font-size: 18px;
  font-weight: 600;
  color: var(--color-text-main);
}
.user-area {
  display: flex;
  align-items: center;
  gap: var(--space-4);
}
.quick-create {
  background: var(--color-accent);
  border: none;
  color: var(--color-nav);
  font-weight: 600;
  min-height: 36px;
  transition: background var(--duration-base) ease-out;
}
.quick-create:hover {
  background: var(--color-accent-hover);
  color: var(--color-nav);
}
.quick-create-icon {
  margin-right: 2px;
}
.username {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  color: var(--color-text-regular);
  outline: none;
}
.user-avatar {
  background: var(--color-primary);
  color: #ffffff;
  font-size: 14px;
  flex-shrink: 0;
}
.username-text {
  max-width: 120px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* ---- 内容区 ---- */
.main-content {
  background: var(--color-bg);
  padding: var(--space-5);
  overflow: auto;
}

/* 折叠态：隐藏用户名文本，缩短间距 */
@media (max-width: 1024px) {
  .username-text {
    display: none;
  }
}
</style>

<!--
  MainLayout.vue — 登录后主页布局
  结构：左侧 el-menu 导航菜单 + 右侧 el-header 顶栏（项目标题 / 当前用户 / 退出按钮）+ 内容区 <router-view />
  退出：调用 authStore.logout() 注销 Token 并跳回登录页。
-->
<script setup lang="ts">
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/store/auth'
import { ArrowDown } from '@element-plus/icons-vue'
import NotificationBell from '@/components/NotificationBell.vue'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()

function handleLogout() {
  authStore.logout()
}

// E2：跳转个人中心
function goProfile() {
  router.push('/profile')
}
</script>

<template>
  <el-container class="main-layout">
    <!-- 左侧菜单：点击项通过 el-menu 的 router 模式直接导航到对应路由 -->
    <el-aside width="200px">
      <el-menu :default-active="route.path" router class="main-menu">
        <el-menu-item index="/dashboard">数据看板</el-menu-item>
        <el-menu-item index="/hazards">隐患管理</el-menu-item>
        <el-menu-item index="/recognition">隐患识别</el-menu-item>
        <el-menu-item index="/ai">AI 助手</el-menu-item>
        <el-menu-item index="/ppt">PPT 工坊</el-menu-item>
        <!-- 管理员菜单（仅 admin 角色可见）：控制台 / 用户管理 / 知识库 / PPT 模板 -->
        <template v-if="authStore.userInfo?.role === 'admin'">
          <el-menu-item index="/admin/console">控制台</el-menu-item>
          <el-menu-item index="/admin/users">用户管理</el-menu-item>
          <el-menu-item index="/admin/kb">知识库管理</el-menu-item>
          <el-menu-item index="/admin/ppt-templates">PPT 模板管理</el-menu-item>
        </template>
      </el-menu>
    </el-aside>
    <el-container>
      <!-- 顶栏：左侧项目标题，右侧通知铃铛 + 用户名下拉（个人中心/退出） -->
      <el-header class="main-header">
        <span class="title">蜀道安全助手</span>
        <div class="user-area">
          <NotificationBell />
          <el-dropdown @command="(cmd: string) => cmd === 'profile' ? goProfile() : handleLogout()">
            <span class="username">
              {{ authStore.userInfo?.real_name || authStore.userInfo?.username }}
              <el-icon><ArrowDown /></el-icon>
            </span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="profile">个人中心</el-dropdown-item>
                <el-dropdown-item command="logout" divided>退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </el-header>
      <!-- 内容区：渲染当前路由对应的子页面 -->
      <el-main>
        <router-view />
      </el-main>
    </el-container>
  </el-container>
</template>

<style scoped>
.main-layout {
  height: 100vh;
}
.main-menu {
  height: 100%;
  border-right: none;
}
.main-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-bottom: 1px solid #eee;
}
</style>

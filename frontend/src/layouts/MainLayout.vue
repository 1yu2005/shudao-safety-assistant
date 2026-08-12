<script setup lang="ts">
import { useRoute } from 'vue-router'
import { useAuthStore } from '@/store/auth'

const route = useRoute()
const authStore = useAuthStore()

function handleLogout() {
  authStore.logout()
}
</script>

<template>
  <el-container class="main-layout">
    <el-aside width="200px">
      <el-menu :default-active="route.path" router class="main-menu">
        <el-menu-item index="/hazards">隐患管理</el-menu-item>
        <el-menu-item index="/ai">AI 助手</el-menu-item>
        <el-menu-item index="/ppt">PPT 工坊</el-menu-item>
      </el-menu>
    </el-aside>
    <el-container>
      <el-header class="main-header">
        <span class="title">蜀道安全助手</span>
        <div class="user-area">
          <span class="username">
            {{ authStore.userInfo?.real_name || authStore.userInfo?.username }}
          </span>
          <el-button link type="primary" @click="handleLogout">退出</el-button>
        </div>
      </el-header>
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

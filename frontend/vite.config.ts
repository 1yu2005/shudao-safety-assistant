import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'

// vite.config.ts — Vite 构建与开发服务器配置
// 1. resolve.alias：路径别名 @ 指向 src/，组件内可用 `@/xxx` 引用源码
// 2. server.proxy：开发环境将 /api 请求代理到后端 8000 端口，避免浏览器跨域
export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    port: 5173,
    proxy: {
      // 前端请求 /api/v1/* 时转发到后端 FastAPI 服务
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
      // 上传图片访问：后端返回相对路径 /uploads/*，代理到后端静态目录
      '/uploads': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
})

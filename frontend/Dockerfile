# ============================================================
# 蜀道安全助手 - frontend 镜像（多阶段：Vite 构建 → Nginx 运行）
# 容器即 Nginx：提供静态资源 + /api 反向代理（SSE 配置见 nginx.conf）
# ============================================================

# 阶段1：Vite 构建
FROM node:20-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm install --registry=https://registry.npmmirror.com
COPY . .
RUN npm run build

# 阶段2：Nginx 运行
FROM nginx:1.25-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]

FROM node:22-alpine AS build
WORKDIR /app/frontend

# 优先使用实际项目的锁文件，保留用户已经安装的前端依赖。
COPY package*.json ./
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi
COPY . .
# 使用现有正式构建命令，包含 TypeScript 类型检查。
RUN npm run build

FROM nginx:1.28-alpine
# 运行阶段只保留编译后的静态资源，不运行 Node 开发服务器。
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/frontend/dist /usr/share/nginx/html
EXPOSE 80

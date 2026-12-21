FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# URL de l'API vue par le NAVIGATEUR (pas par le conteneur).
ARG VITE_API_URL=http://127.0.0.1:8010
ENV VITE_API_URL=$VITE_API_URL
RUN npm run build

# Image non-root (uid 101), compatible avec la Pod Security « restricted » de Kubernetes.
FROM nginxinc/nginx-unprivileged:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080

FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# URLs vues par le navigateur.
ARG NUXT_PUBLIC_API_URL=http://127.0.0.1:8010
ARG NUXT_PUBLIC_ALERTS_URL=http://127.0.0.1:8020
ENV NUXT_PUBLIC_API_URL=$NUXT_PUBLIC_API_URL NUXT_PUBLIC_ALERTS_URL=$NUXT_PUBLIC_ALERTS_URL NUXT_TELEMETRY_DISABLED=1
RUN npx nuxi generate

FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/.output/public /usr/share/nginx/html
EXPOSE 80

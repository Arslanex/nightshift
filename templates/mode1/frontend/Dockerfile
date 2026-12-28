FROM node:24-slim AS build
WORKDIR /srv/frontend
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# Tarayıcıya giden değerler derleme anında gömülür. Yalnız VITE_ önekli anahtarlar buraya gelir.
ARG VITE_API_BASE=/api
ARG VITE_SITE_NAME=Site
ENV VITE_API_BASE=$VITE_API_BASE VITE_SITE_NAME=$VITE_SITE_NAME
RUN npx vite build && chmod -R a+rX dist

# Kök kullanıcısı olmayan nginx; 8080'i dinler.
FROM nginxinc/nginx-unprivileged:1.30-alpine
COPY --from=build /srv/frontend/dist /usr/share/nginx/html

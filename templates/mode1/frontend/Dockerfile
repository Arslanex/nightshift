FROM node:22-slim AS build
WORKDIR /srv/frontend
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# Tarayıcıya giden değerler derleme anında gömülür. Yalnız VITE_ önekli anahtarlar buraya gelir.
ARG VITE_API_BASE=/api
ARG VITE_SITE_NAME=Bülten
ENV VITE_API_BASE=$VITE_API_BASE VITE_SITE_NAME=$VITE_SITE_NAME
RUN npx vite build

FROM nginx:1.27-alpine
COPY --from=build /srv/frontend/dist /usr/share/nginx/html

# Frontend container image: build the static site, then serve it with nginx.
# Build from the frontend/ folder:
#   docker build --build-arg VITE_API_BASE_URL=http://localhost:8000 -t twiggy-frontend .

# ---- Stage 1: build ----
FROM node:24.24-alpine AS build
WORKDIR /app

COPY package.json package-lock.json .npmrc ./
RUN npm ci

COPY . .
# Baked into the JavaScript bundle at build time. Must not be a secret.
ARG VITE_API_BASE_URL=http://localhost:8000
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
RUN npm run build

# ---- Stage 2: serve ----
FROM nginx:1.30-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080

# Build the React app, then serve the static files with nginx.

FROM node:24.18.0-alpine AS build
WORKDIR /app
# Install dependencies first so this layer is cached when only the source changes.
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# Type-checks (including tests) and builds into dist/.
RUN npm run build

FROM nginx:1.30.8-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
HEALTHCHECK --interval=10s --timeout=5s --start-period=5s --retries=5 \
    CMD wget -q -O /dev/null http://127.0.0.1/ || exit 1

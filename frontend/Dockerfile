# Auron frontend image: build the bundle, then serve it with nginx.
#
# The build takes no API base URL. The app calls `/api/...` relatively everywhere, so the
# same bundle works behind any hostname and the session cookie stays same-origin — which is
# what the auth model needs. nginx proxies `/api` to the backend service below.
FROM node:22-alpine AS builder

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY . .
RUN npm run build


FROM nginx:1.29-alpine AS runtime

# `envsubst` is for the resolver address only; templates are rendered at start so the same
# image can reach the backend by service name in Compose or by any other name elsewhere.
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/dist /usr/share/nginx/html

EXPOSE 8080

HEALTHCHECK --interval=15s --timeout=3s --start-period=5s --retries=3 \
    CMD wget -q --spider http://127.0.0.1:8080/healthz || exit 1

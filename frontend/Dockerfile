FROM scratch AS frontend_cache
FROM node@sha256:7d44e1134e45410e9d513b5b0ca605e0d5b2140eee40fcf77e85f3dded87e4ce AS build
WORKDIR /src
COPY package*.json ./
ARG OFFLINE_BUILD=0
RUN --mount=type=bind,from=frontend_cache,target=/packages \
    --mount=type=bind,source=build/cache.mjs,target=/verify.mjs \
    --mount=type=tmpfs,target=/npm \
    set -e; if [ "$OFFLINE_BUILD" = 1 ]; then \
      node /verify.mjs verify /packages; \
      cp -R /packages/_cacache /npm/; \
      export npm_config_offline=true npm_config_cache=/npm; fi; \
    npm ci --ignore-scripts --no-audit --no-fund --no-update-notifier
COPY index.html vite.config.js ./
COPY src ./src
COPY build ./build
ARG LOCAL_AUTH_ONLY=$OFFLINE_BUILD
RUN BIZ_LOCAL_AUTH_ONLY="$LOCAL_AUTH_ONLY" npm run build

FROM nginx@sha256:c3f899dfd6a13c4ef53d4337cd87a0cef3f0cd8c908dd6f37ba72caefa06bfbe
COPY nginx.conf /etc/nginx/nginx.conf
COPY --from=build /src/dist /usr/share/nginx/html
USER 10001:10001
ENTRYPOINT ["nginx", "-e", "stderr", "-g", "daemon off;"]

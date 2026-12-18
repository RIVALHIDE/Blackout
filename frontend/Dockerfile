FROM node:24-bookworm-slim AS build
WORKDIR /source/frontend
ARG BLACKOUT_API_ORIGIN=http://backend:8000
ENV BLACKOUT_API_ORIGIN=$BLACKOUT_API_ORIGIN NEXT_TELEMETRY_DISABLED=1
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
COPY docs/*-benchmark.json /source/docs/
RUN npm run build -- --webpack

FROM node:24-bookworm-slim
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1
COPY --from=build --chown=node:node /source/frontend /app
USER node
EXPOSE 3000
CMD ["node", "node_modules/next/dist/bin/next", "start", "--hostname", "0.0.0.0"]

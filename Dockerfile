FROM node:22-alpine AS frontend
WORKDIR /build
COPY frontend/package.json ./
RUN npm install
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY --from=frontend /build/dist ./static
COPY scripts/run-app.sh /usr/local/bin/run-app
RUN chmod +x /usr/local/bin/run-app
EXPOSE 8000
ENTRYPOINT ["/usr/local/bin/run-app"]

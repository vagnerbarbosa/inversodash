# Build stage
FROM node:20-alpine AS builder

WORKDIR /app

# Copiar arquivos de configuração
COPY package.json ./

# Instalar dependências
RUN npm install

# Copiar código fonte
COPY . .

# Build
RUN npm run build

# Production stage
FROM nginx:alpine

# Criar usuário não-root para nginx (usando UID diferente para evitar conflito)
RUN addgroup -g 1001 nginxgroup && adduser -u 1001 -G nginxgroup -s /bin/sh -D nginxuser

# Copiar build do frontend
COPY --from=builder /app/dist /usr/share/nginx/html

# Copiar configuração do nginx
COPY nginx.conf /etc/nginx/conf.d/default.conf

# Criar diretório para PID do nginx com permissões para o usuário não-root
RUN mkdir -p /tmp/nginx && chown -R nginxuser:nginxgroup /tmp/nginx

# Ajustar permissões
RUN chown -R nginxuser:nginxgroup /usr/share/nginx/html && \
    chown -R nginxuser:nginxgroup /var/cache/nginx && \
    chown -R nginxuser:nginxgroup /var/log/nginx && \
    chown -R nginxuser:nginxgroup /etc/nginx/conf.d

# Remover user directive do nginx.conf e configurar PID em /tmp
RUN sed -i '/^user/d' /etc/nginx/nginx.conf && \
    sed -i 's|/var/run/nginx.pid|/tmp/nginx/nginx.pid|' /etc/nginx/nginx.conf

# Mudar para usuário não-root
USER nginxuser

# Expose port
EXPOSE 8080

# Iniciar nginx
CMD ["nginx", "-g", "daemon off;", "-c", "/etc/nginx/nginx.conf"]

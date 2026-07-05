# Build stage
FROM node:20-alpine AS builder

WORKDIR /app

# Criar usuário não-root para build
RUN addgroup -g 1000 appgroup && adduser -u 1000 -G appgroup -s /bin/sh -D appuser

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

# Criar usuário não-root para nginx
RUN addgroup -g 1000 nginxgroup && adduser -u 1000 -G nginxgroup -s /bin/sh -D nginxuser

# Copiar build do frontend
COPY --from=builder /app/dist /usr/share/nginx/html

# Copiar configuração do nginx
COPY nginx.conf /etc/nginx/conf.d/default.conf

# Ajustar permissões
RUN chown -R nginxuser:nginxgroup /usr/share/nginx/html && \
    chown -R nginxuser:nginxgroup /var/cache/nginx && \
    chown -R nginxuser:nginxgroup /var/log/nginx && \
    chown -R nginxuser:nginxgroup /etc/nginx/conf.d

# Remover user directive do nginx.conf (será definido via comando)
RUN sed -i '/^user/d' /etc/nginx/nginx.conf

# Mudar para usuário não-root
USER nginxuser

# Expose port
EXPOSE 8080

# Iniciar nginx
CMD ["nginx", "-g", "daemon off;", "-c", "/etc/nginx/nginx.conf"]

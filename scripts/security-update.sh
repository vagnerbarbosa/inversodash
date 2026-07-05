#!/bin/bash
# Script de atualização de segurança
# Aplica apenas atualizações seguras e testadas

set -e

echo "🔒 InversoDash - Atualização de Segurança"
echo "=========================================="

# Verificar se estamos no diretório correto
if [ ! -f "docker-compose.yml" ]; then
    echo "❌ Erro: Execute este script na raiz do projeto"
    exit 1
fi

echo ""
echo "📦 Passo 1: Atualizando Frontend (Vite)..."
cd frontend

# Backup do package.json
cp package.json package.json.backup

# Atualizar Vite para versão segura (5.4.12)
npm install vite@5.4.12 --save-dev

# Testar build
echo "🧪 Testando build..."
npm run build

echo ""
echo "✅ Frontend atualizado com sucesso!"

# Limpar backup
rm package.json.backup

cd ..

echo ""
echo "🐍 Passo 2: Verificando Backend..."
cd backend

# Verificar se requirements.txt está atualizado
if grep -q "python-socketio==5.16.2" requirements.txt; then
    echo "✅ python-socketio já atualizado (5.16.2)"
else
    echo "⚠️  python-socketio precisa ser atualizado"
    echo "    Execute: pip install python-socketio==5.16.2"
fi

cd ..

echo ""
echo "🐳 Passo 3: Reconstruindo containers..."
docker compose build --no-cache
docker compose up -d

echo ""
echo "✅ Atualização de segurança concluída!"
echo ""
echo "📋 Próximos passos:"
echo "   1. Teste o dashboard: http://localhost"
echo "   2. Verifique os logs: make logs"
echo "   3. Commite as mudanças: git add frontend/package*.json && git commit"
echo ""

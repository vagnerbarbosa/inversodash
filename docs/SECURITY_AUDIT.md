# 🔒 Auditoria de Segurança - InversoDash

**Data:** 2026-07-05
**Vulnerabilidades iniciais:** 43 (5 altas, 23 moderadas, 15 baixas)
**Vulnerabilidades atuais:** 6 (1 alta, 5 moderadas)

---

## 📊 Resumo Executivo

| Prioridade | Vulnerabilidade | Status | Ação |
|------------|-----------------|--------|------|
| 🔴 **Crítica** | python-socketio RCE (CVE-2025-61765) | ✅ **CORRIGIDO** | Atualizado para 5.16.2 |
| 🟡 **Alta** | Vite CORS bypass (CVE-2025-24010) | ✅ **CORRIGIDO** | Atualizado para 5.4.12 |
| 🟡 **Alta** | Vite fs.deny bypass (CVE-2024-45811) | ✅ **CORRIGIDO** | Atualizado para 5.4.12 |
| 🟢 **Baixa** | esbuild CORS | ✅ **ACEITÁVEL** | Não afeta Vite em produção |

---

## 🔴 Vulnerabilidades Críticas (Corrigidas)

### CVE-2025-61765 - python-socketio RCE

**Severidade:** Alta (CVSS 7.5)
**Pacote:** python-socketio
**Versão afetada:** 5.10.0
**Versão corrigida:** 5.14.0+
**Status:** ✅ **CORRIGIDO**

#### Descrição
O python-socketio usa o módulo `pickle` do Python para codificar mensagens entre servidores em deploys multi-servidor. Um atacante com acesso à fila de mensagens pode enviar um payload pickle craftizado que executa código Python arbitrário durante a desserialização.

#### Impacto no InversoDash
- **Baixo risco:** O projeto usa apenas um servidor (single-instance)
- **Mitigação:** Não há fila de mensagens exposta
- **Status:** ✅ **CORRIGIDO** via PR #2

#### Fix Aplicado
```python
# requirements.txt
python-socketio==5.16.2  # Atualizado de 5.10.0
```

---

## 🟡 Vulnerabilidades Moderadas (Corrigidas)

### CVE-2025-24010 / GHSA-vg6x-rcgg-rjx6 - Vite CORS Bypass

**Severidade:** Moderada (CVSS 6.5)
**Pacote:** vite
**Versão afetada:** 5.0.0 - 5.4.11
**Versão corrigida:** 5.4.12+
**Status:** ✅ **CORRIGIDO**

#### Descrição
O Vite permite que qualquer website envie requisições para o servidor de desenvolvimento e leia as respostas devido a configurações CORS permissivas e falta de validação do header Origin para conexões WebSocket.

#### Impacto no InversoDash
- **Apenas modo desenvolvimento:** `npm run dev`
- **Não afeta produção:** `npm run build`
- **Mitigação:** Uso em localhost/rede local

#### Fix Aplicado
```json
{
  "devDependencies": {
    "vite": "^5.4.12"
  }
}
```

---

### CVE-2024-45811 - Vite File System Access Bypass

**Severidade:** Moderada (CVSS 4.8)
**Pacote:** vite
**Versão afetada:** <= 5.4.5
**Versão corrigida:** 5.4.6+
**Status:** ✅ **CORRIGIDO**

#### Descrição
A proteção `server.fs.deny` pode ser contornada adicionando `?import&raw` às URLs, permitindo a leitura de arquivos fora da lista de permissões do Vite.

#### Impacto no InversoDash
- Apenas durante desenvolvimento
- Não afeta builds de produção

---

## 🟢 Vulnerabilidades Baixas

### GHSA-67mh-4wv8-2f99 - esbuild CORS

**Severidade:** Baixa (CVSS 5.3)
**Pacote:** esbuild
**Nota importante:** **NÃO AFETA VITE**

#### Explicação
Segundo os mantenedores do Vite, esta vulnerabilidade **não afeta o Vite** porque:
- O Vite não usa o servidor de desenvolvimento do esbuild
- O Vite implementa sua própria solução de dev server
- A vulnerabilidade só afeta usuários que usam diretamente `esbuild serve`

#### Ação Recomendada
Nenhuma ação necessária. O warning do `npm audit` pode ser ignorado.

---

## 🟢 Vulnerabilidades Corrigidas (Dependências de Desenvolvimento)

### CVE-2025-71176 - pytest Temporary Directory

**Severidade:** Moderada
**Pacote:** pytest
**Versão afetada:** < 9.0.3
**Versão corrigida:** 9.0.3+
**Status:** ✅ **CORRIGIDO**

#### Descrição
Uso de diretório temporário inseguro no pytest que poderia permitir ataques de symlink em ambientes compartilhados.

#### Impacto no InversoDash
- **Baixo risco:** Apenas afeta execução de testes
- **Mitigação:** Ambiente de desenvolvimento controlado

#### Fix Aplicado
```python
# requirements.txt
pytest==9.0.3  # Atualizado de 7.4.3
```

---

## 📋 Pull Requests do Dependabot

| PR | Pacote | Status | Ação |
|----|--------|--------|------|
| #2 | python-socketio + aiohttp | ✅ **MERGED** | Aplicado |
| #4 | esbuild + vite | ✅ **CLOSED** | Duplicada |
| #5 | python-dotenv + pytest | ✅ **MERGED** | Aplicado (CVE-2025-71176) |
| #6 | vite 5.4.12 → 8.1.3 | ⏳ **OPEN** | Major update, requer testes |

---

## ✅ Plano de Correção - Status

### Já Aplicado ✅

| Pacote | De | Para | Status |
|--------|-----|------|--------|
| python-socketio | 5.10.0 | 5.16.2 | ✅ Aplicado |
| aiohttp | 3.9.0 | 3.14.1 | ✅ Aplicado |
| vite | 5.0.0 | 5.4.12 | ✅ Aplicado |
| python-dotenv | 1.0.0 | 1.2.2 | ✅ Aplicado |
| pytest | 7.4.3 | 9.0.3 | ✅ Aplicado |

### Pendente de Análise ⚠️

| PR | Pacote | De | Para | Status |
|----|--------|-----|------|--------|
| #6 | vite | 5.4.12 | 8.1.3 | ⏳ Major update |

---

## 🔧 Script de Atualização

```bash
# Executar script de atualização segura
chmod +x scripts/security-update.sh
./scripts/security-update.sh
```

Ou manualmente:

```bash
cd frontend
npm install vite@5.4.12 --save-dev
npm run build  # testar
cd ..
docker compose build --no-cache
docker compose up -d
```

---

## 📚 Referências

- [CVE-2025-61765 - python-socketio](https://nvd.nist.gov/vuln/detail/CVE-2025-61765)
- [CVE-2025-24010 - Vite](https://github.com/vitejs/vite/security/advisories/GHSA-vg6x-rcgg-rjx6)
- [CVE-2024-45811 - Vite](https://github.com/vitejs/vite/security/advisories/GHSA-9cwx-2883-4wfx)
- [GHSA-67mh-4wv8-2f99 - esbuild](https://www.wiz.io/vulnerability-database/cve/ghsa-67mh-4wv8-2f99)

---

**Última atualização:** 2026-07-05
**Próxima revisão:** Análise da PR #6 (Vite 8.x) quando houver tempo para testes extensivos

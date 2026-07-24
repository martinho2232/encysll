# Tutorial Atualizado - Deploy na VPS

Este tutorial cobre como subir as atualizações mais recentes do projeto para a VPS, incluindo o novo sistema de **Builder** (gerador de executável via frontend) e todas as melhorias do dashboard.

---

## Arquitetura Atualizada

```
[ALVO] start.py ──WS──> [VPS] relay_server.py <──WS── [OPERADOR] dashboard.html
                                                              │
                                                    [LOCAL] builder.py (porta 7799)
```

| Componente | Onde roda | Função |
|------------|-----------|--------|
| `relay_server.py` | VPS (porta 8765) | Relay WebSocket entre alvo e operador |
| `dashboard.html` | Navegador do operador | Interface de controle e monitoramento |
| `builder.py` | Máquina local do operador (porta 7799) | Gera executáveis .exe com ícone customizado |
| `start.py` | Máquina do alvo | Client que conecta ao relay |

---

## Arquivos que Precisam Ir para a VPS

Na VPS, apenas o **relay_server.py** precisa rodar. O dashboard e o builder ficam na sua máquina local.

| Arquivo | Destino | Obrigatório na VPS |
|---------|---------|-------------------|
| `relay_server.py` | `/opt/jokerspy/` | Sim |
| `dashboard.html` | Sua máquina local | Não (abre no navegador) |
| `builder.py` | Sua máquina local | Não (roda local) |
| `start.py` | Máquina do alvo | Não |

---

## Passo 1: Atualizar o Relay Server na VPS

### Via SCP (Linux/Mac/PowerShell)

```bash
# Do seu PC local, envie o relay_server.py atualizado
scp relay_server.py root@SEU_IP_VPS:/opt/jokerspy/relay_server.py
```

### Via PowerShell (Windows)

```powershell
# Se usar senha
scp C:\Users\Administrator\Downloads\espião\espião\relay_server.py root@SEU_IP_VPS:/opt/jokerspy/
```

### Reiniciar o serviço na VPS

```bash
# Conectar na VPS
ssh root@SEU_IP_VPS

# Se usa systemd
systemctl restart jokerspy
systemctl status jokerspy

# Se usa screen
screen -r jokerspy
# Ctrl+C para parar, depois:
python3 /opt/jokerspy/relay_server.py
# Ctrl+A, D para desanexar
```

---

## Passo 2: Configurar o Dashboard (Máquina Local)

O `dashboard.html` abre direto no navegador. Verifique que o IP do WebSocket está correto:

```javascript
// Procure esta linha no dashboard.html (geralmente perto do início do <script>)
const socketUrl = 'ws://SEU_IP_VPS:8765';
```

Se você usa SSL/WSS:
```javascript
const socketUrl = 'wss://SEU_IP_VPS:8765';
```

---

## Passo 3: Usar o Builder (Gerador de Executável)

O Builder é um servidor HTTP local que compila o `start.py` em `.exe` com configurações customizadas.

### Requisitos locais

```cmd
pip install pyinstaller
```

### Executar o Builder

```cmd
cd C:\Users\Administrator\Downloads\espião\espião
python builder.py
```

O servidor inicia na porta 7799. Você verá:
```
==================================================
  BUILDER SERVER v1.0
  Porta: 7799
  Projeto: C:\Users\Administrator\Downloads\espião\espião
  Dist: C:\Users\Administrator\Downloads\espião\espião\dist
  Ícones: C:\Users\Administrator\Downloads\espião\espião\icons
==================================================
```

### Usar pelo Dashboard

1. Abra o `dashboard.html` no navegador
2. Clique no botão **Builder** na barra superior (sempre visível)
3. Configure: nome do exe, IP do relay, persistência, ícone, etc.
4. Clique em **Compilar**
5. Acompanhe o progresso em tempo real
6. Baixe o `.exe` gerado

### Trocar o Ícone

1. No modal do Builder, clique em **Upload .ico**
2. Selecione um arquivo `.ico` ou `.png`
3. O ícone aparece na galeria e fica selecionado
4. Ao compilar, o executável terá o ícone escolhido

Os ícones ficam salvos na pasta `icons/` para reutilização futura.

---

## Passo 4: Atualizar o Executável do Alvo

Após gerar um novo `.exe` pelo Builder:

1. O arquivo fica em `dist/NomeEscolhido.exe`
2. Envie para o alvo por qualquer método (email, USB, download, etc.)
3. O executável já vem configurado com o IP do relay correto

---

## Passo 5: Verificar Tudo Funcionando

### Checklist

| Item | Como verificar |
|------|---------------|
| Relay na VPS | `curl -s http://SEU_IP_VPS:8765` (deve recusar, é WebSocket) |
| Porta aberta | `nmap -p 8765 SEU_IP_VPS` ou `Test-NetConnection SEU_IP_VPS -Port 8765` |
| Dashboard conecta | Abrir dashboard.html, status deve mostrar "Conectado" |
| Builder local | `curl http://127.0.0.1:7799/ping` deve retornar `{"status":"ok"}` |
| Alvo conecta | Executar o .exe no alvo, deve aparecer na lista do dashboard |

---

## Comandos Úteis na VPS

```bash
# Ver logs do relay em tempo real
journalctl -u jokerspy -f

# Verificar se está rodando
systemctl status jokerspy

# Reiniciar após atualização
systemctl restart jokerspy

# Ver conexões ativas na porta
ss -tlnp | grep 8765

# Verificar uso de memória/CPU
htop
```

---

## Atualização Rápida (Resumo)

Quando fizer alterações e precisar atualizar:

```bash
# 1. Enviar relay atualizado para VPS (se modificou)
scp relay_server.py root@SEU_IP_VPS:/opt/jokerspy/

# 2. Reiniciar na VPS
ssh root@SEU_IP_VPS "systemctl restart jokerspy"

# 3. Dashboard - basta recarregar no navegador (F5)

# 4. Builder - basta reiniciar o python builder.py local

# 5. Novo .exe - usar o Builder no dashboard para recompilar
```

---

## Estrutura de Arquivos Atualizada

```
espião/
├── dashboard.html          # Frontend (operador) - ATUALIZADO com Builder
├── relay_server.py         # Relay WebSocket (VPS)
├── builder.py              # NOVO: Servidor local para gerar .exe
├── start.py                # Client/alvo (base para compilação)
├── start.spec              # Spec do PyInstaller
├── requirements.txt        # Dependências Python do alvo
├── README.md               # Documentação original
├── tutorial_atualizado.md  # Este arquivo
├── icons/                  # NOVO: Ícones para o Builder
│   └── (seus .ico aqui)
├── dist/                   # Executáveis gerados
│   └── *.exe
├── logger_light.py         # Versão light do keylogger
├── log_decryptor.py        # Descriptografador de logs
├── rsa_key_generator.py    # Gerador de chaves RSA
├── service_installer.py    # Instalador de serviço Windows
├── service_keylogger.py    # Keylogger como serviço
└── uninstall.py            # Desinstalador do alvo
```

---

## Troubleshooting

| Problema | Solução |
|----------|---------|
| Builder offline no dashboard | Verifique se `python builder.py` está rodando no terminal |
| Dashboard não conecta | Verifique IP/porta no `socketUrl` e se a VPS está com porta 8765 aberta |
| Build falha | Verifique se `pyinstaller` está instalado: `pip install pyinstaller` |
| Ícone não aparece no .exe | Use formato `.ico` (não `.png`). Converta em: https://convertio.co/png-ico/ |
| Alvo não aparece no dashboard | Verifique se o `relay_url` no .exe aponta para o IP correto da VPS |
| Erro de permissão na VPS | Use `sudo` ou execute como root |
| Relay cai após fechar SSH | Use `systemd` ou `screen` para manter em background |

---

## Notas de Segurança

- O `builder.py` roda apenas em `127.0.0.1` (localhost) - não é acessível externamente
- Tokens de autenticação estão em `relay_server.py` (variáveis `DASHBOARD_TOKEN` e `TARGET_TOKEN`)
- Para produção, altere os tokens padrão e considere usar SSL/WSS
- O Builder nunca modifica o `start.py` original - cria cópias temporárias para compilação

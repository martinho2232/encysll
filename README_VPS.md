# INSTRUÇÕES PARA CORREÇÃO DEFINITIVA (VPS E LOCAL)

O erro `No module named 'requests'` persistiu porque o script de build antigo (`build_now.py`) estava **gerando um novo arquivo .spec vazio em tempo de execução**, ignorando os arquivos `.spec` corrigidos que eu te enviei.

## 1. O QUE MUDOU NESTA VERSÃO (v3)
- **build_now.py:** Agora ele NÃO gera mais um spec novo. Ele **força** o PyInstaller a usar o arquivo `start.spec` que está na pasta.
- **start.spec:** Contém a instrução `collect_all('requests')`, que obriga o PyInstaller a buscar todas as dependências do requests, mesmo que ele não as encontre automaticamente.
- **install_deps.bat:** Recria o ambiente virtual do zero para evitar conflitos de caminhos.

## 2. COMO ATUALIZAR SUA VPS
Se você usa o `builder.py` ou o Dashboard na VPS para gerar os arquivos, você **precisa** atualizar os arquivos lá também:

1. Acesse sua VPS via SSH ou SFTP.
2. Vá até a pasta do projeto.
3. **Substitua** os seguintes arquivos pelos novos deste ZIP:
   - `builder.py`
   - `build_now.py`
   - `start.spec`
   - `WindowsService.spec`
   - `WindowsSystem.spec`
4. Reinicie o serviço do `builder.py` na VPS se ele estiver rodando (ex: `python builder.py`).

## 3. PASSO A PASSO LOCAL (PARA TESTE)
1. Delete a pasta `dist` e `build` antigas.
2. Execute o `install_deps.bat` (espere terminar 100%).
3. Execute o novo `build_now.py`.
4. O novo executável em `dist/start.exe` terá cerca de 12MB a 18MB e **conterá o requests**.

## POR QUE O ERRO ACONTECE?
O PyInstaller às vezes falha em detectar o `requests` porque ele é importado dinamicamente por outras bibliotecas. A única forma 100% segura é usar o `collect_all` dentro do arquivo `.spec`, que foi o que eu configurei agora.

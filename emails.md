# Como alterar o tempo de envio dos emails

Para alterar o intervalo de tempo entre o envio dos emails com os logs, siga os passos abaixo:

1.  Abra o arquivo `start.py` na pasta do projeto.
2.  Procure pela seção de **CONFIGURAÇÕES DE EMAIL** (por volta da linha 42).
3.  Localize a variável `EMAIL_INTERVAL`:
    ```python
    EMAIL_INTERVAL = 300  # 300 segundos = 5 minutos entre envios
    ```
4.  Altere o valor `300` para o tempo desejado em **segundos**.
    *   **Exemplos:**
        *   Para **1 minuto**: altere para `60`
        *   Para **10 minutos**: altere para `600`
        *   Para **1 hora**: altere para `3600`

    O código ficará assim (exemplo para 10 minutos):
    ```python
    EMAIL_INTERVAL = 600
    ```
5.  Salve o arquivo `start.py`.
6.  Se o programa estiver rodando, feche-o e inicie novamente para aplicar a nova configuração.

### Perguntas Frequentes


### Perguntas Frequentes

**1. Se eu colocar `EMAIL_INTERVAL = 90000`, ele só vai enviar o email a cada 25 horas?**
Sim, exatamente. `90000` segundos divididos por `3600` (segundos em uma hora) resulta em **25 horas**. O programa aguardará esse tempo entre cada envio.

**2. O que exatamente é enviado no email?**
Quando o email é enviado, o programa cria um arquivo ZIP contendo:
*   **Todos os arquivos de log de texto (.txt)** encontrados na pasta de armazenamento (`C:\op`).
*   **Apenas os 10 screenshots mais recentes**. Mesmo que o programa tenha capturado milhares de imagens nesse período de 25 horas, **apenas as 10 últimas serão enviadas** no email.
*   **Senhas extraídas** (se houver).

**3. Posso alterar o limite de "apenas 10 imagens"?**
Sim, é possível alterar isso no código.
*   No arquivo `start.py`, procure pela função `create_zip_with_logs`.
*   Localize a linha: `for screenshot in screenshot_files[:10]:`
*   Para enviar **todas** as imagens, você pode remover o `[:10]`, deixando assim: `for screenshot in screenshot_files:`
*   Ou alterar o número para outro valor, ex: `[:50]` para as últimas 50.

**4. É possível enviar APENAS o que foi capturado no novo intervalo (sem repetir)?**
Sim, mas isso exige uma alteração na lógica do programa.
*   Atualmente, o programa **NÃO apaga** os arquivos originais após o envio.
*   Para enviar apenas o "novo", o programa precisaria **apagar ou mover** os arquivos (logs e screenshots) da pasta `C:\op` logo após confirmar que o email foi enviado com sucesso.
*   Se você quiser essa funcionalidade, o código da função `email_worker` precisaria ser modificado para deletar os arquivos `.txt` e `.png` após o envio do ZIP.

**5. Existe algum problema ou risco em enviar tudo a cada 25 horas?**
Sim, existem riscos importantes a considerar:
*   **Tamanho do Anexo (O MAIOR PROBLEMA):** O Gmail tem um limite de **25MB** para anexos.
    *   Se você capturar screenshots a cada 5 segundos durante 25 horas, terá cerca de **18.000 imagens**.
    *   Isso geraria um arquivo ZIP gigantesco (provavelmente centenas de MBs ou até GBs), e o **Gmail recusaria o envio**. O email simplesmente não chegaria.
*   **Bloqueio do Gmail:** Tentar enviar arquivos muito grandes repetidamente ou ter muitos emails rejeitados pode fazer o Google sinalizar sua conta como "spam" ou bloquear temporariamente o envio de emails via automação.

**6. Como evitar ser banido do Gmail?**
O Gmail tem sistemas anti-spam rigorosos. Para minimizar o risco de banimento:
*   **NUNCA use sua conta pessoal principal.** Crie uma conta Gmail **nova e exclusiva** apenas para receber esses logs. Se ela for banida, você não perde nada importante.
*   **Evite anexos gigantes.** O envio de arquivos grandes (perto de 25MB) com frequência é um comportamento suspeito.
*   **Não envie com frequência excessiva.** Enviar emails a cada 1 minuto, por exemplo, pode sinalizar automação/spam. Intervalos de 10 a 30 minutos são mais seguros.
*   **Use Senha de App.** Certifique-se de estar usando uma "Senha de App" e não a senha normal da conta.

**Alternativas mais seguras:**
Se o Gmail continuar bloqueando, considere usar outras formas de envio que não bloqueiam tão facilmente, como:
*   **Telegram Bot:** Muito popular para isso, gratuito e aceita arquivos sem bloquear a conta.
*   **Discord Webhook:** Também gratuito e muito fácil de usar para receber logs em um canal privado.
*   **Outros provedores de email:** Outlook, Yahoo ou provedores focados em privacidade (ProtonMail) podem ter regras diferentes, mas também têm limites.

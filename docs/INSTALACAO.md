# Instalação passo a passo

Conta com cerca de 30 minutos, uma única vez. Não precisas de instalar nada no computador.
Os nomes de alguns botões podem mudar; o caminho é este.

> **Nunca partilhes** as chaves dos passos 2 a 4 em mensagens ou ficheiros. O único sítio delas é o passo 5.

## 1. Criar o repositório no GitHub

1. Em <https://github.com/new>, dá um nome (por exemplo `curi-shorts`) e escolhe **Public**. É isto que torna as máquinas gratuitas. O código e o registo ficam visíveis; as chaves não.
2. Envia para lá **todo** o conteúdo do projeto, incluindo a pasta escondida `.github`.
   - Pelo site: **uploading an existing file** e arrasta tudo o que está dentro da pasta. Em Windows e Mac, confirma que `.github` foi também; no Mac, `Cmd+Shift+.` mostra pastas escondidas.
3. Em **Settings → Actions → General → Workflow permissions**, escolhe **Read and write permissions** e grava.

## 2. Chave do Gemini (escreve os guiões)

1. Abre <https://aistudio.google.com/apikey> e entra com a tua conta Google.
2. Carrega em **Create API key** e guarda a chave. Não é preciso cartão.

## 3. Autorizar o YouTube: criar a aplicação

Usa a **mesma conta Google do canal**. O modo pessoal não exige validação nem publicação da app, e a autorização não expira ao fim de 7 dias.

1. Abre <https://console.cloud.google.com/auth/overview/personal> e escolhe **Web application**.
2. Em **Authorized redirect URIs**, cola exatamente `https://developers.google.com/oauthplayground`.
3. Aceita os termos e carrega em **Continue**.
4. Carrega em **Download JSON** antes de fechar a janela: o **Client secret** não volta a ser mostrado. Os valores estão em `client_id` e `client_secret`. Nunca ponhas este ficheiro no repositório.
5. Em <https://console.cloud.google.com/apis/library/youtube.googleapis.com>, confirma no topo que está selecionado o projeto novo (costuma chamar-se `personal-mode-app`) e carrega em **Enable**.

## 4. Autorizar o YouTube: obter o *refresh token*

1. Abre <https://developers.google.com/oauthplayground/>.
2. Na roda dentada, em cima à direita: **OAuth flow** em *Server-side*, **Access type** em *Offline*, e marca **Use your own OAuth credentials**. Cola o Client ID e o Client secret.
3. Em **Step 1**, na caixa *Input your own scopes*, escreve `https://www.googleapis.com/auth/youtube.upload` e carrega em **Authorize APIs**.
4. Escolhe a conta e o **canal** certo. Se surgir um aviso de aplicação não verificada, é a tua própria aplicação: **Advanced → Go to…**. Esta permissão só deixa enviar vídeos.
5. Em **Step 2**, carrega em **Exchange authorization code for tokens** e guarda o **Refresh token**.

Se aparecer `redirect_uri_mismatch`, espera uns minutos e repete. Se um dia o sistema disser *YouTube sign-in refused*, repete só este passo 4.

## 5. Guardar as chaves no GitHub

No repositório: **Settings → Secrets and variables → Actions → New repository secret**. Cria estes quatro, com estes nomes exatos:

| Nome | Valor |
|---|---|
| `GEMINI_API_KEY` | chave do passo 2 |
| `YT_CLIENT_ID` | passo 3 |
| `YT_CLIENT_SECRET` | passo 3 |
| `YT_REFRESH_TOKEN` | passo 4 |

## 6. Primeiro teste, sem publicar

1. Abre **Actions → Daily Short → Run workflow**.
2. Em *Ready-made storyboard*, escreve `boards/demo_heart.json` e carrega em **Run workflow**. Não usa o Gemini e nunca é enviado para o YouTube.
3. No fim, abre a execução e descarrega **video**, em *Artifacts*.

## 7. Primeiro vídeo a sério

Repete com tudo vazio. O vídeo é publicado no teu canal como **público**, sem mais nenhum passo teu.

A partir daqui sai um vídeo público por dia, sozinho, às 16:17 UTC (o GitHub pode atrasar-se alguns minutos). Para parar: **Actions → Daily Short → ⋯ → Disable workflow**.

## No dia a dia

- **Dar temas**: edita `data/topics.txt` no site do GitHub, um tema por linha, em português ou inglês. São usados por ordem.
- **Pedir um vídeo já**: **Run workflow** e escreve o tema em *Topic*.
- **Rever antes de publicar** (opcional): em `config/config.yaml`, muda `privacy: public` para `privacy: private`.
- **Mudar a hora**: em `.github/workflows/daily.yml`, na linha `cron` (minuto e hora, em UTC).
- **Três vídeos por dia**: no mesmo ficheiro, apaga o `# ` das outras duas linhas `cron`.
- **Mais rápido ou mais nítido**: `render_scale` e `samples` em `config/config.yaml`.

## Publicar um vídeo já feito

Para um vídeo feito noutro sítio (por exemplo no DaVinci AI), usa em **Actions** o fluxo **Publish a finished video**, com o endereço do MP4, o título e a descrição. Recusa vídeos que não sejam verticais, sem som ou repetidos. Não conta como o vídeo do dia nem altera o horário.

## Quando algo falha

O sistema repete sozinho duas vezes. Se não resolver, abre um *issue* com a ligação para o erro.

| Mensagem | O que fazer |
|---|---|
| `GEMINI_API_KEY` em falta ou recusada | Repete o passo 2 e atualiza o segredo |
| `YouTube sign-in refused` | Repete o passo 4 e atualiza `YT_REFRESH_TOKEN` |
| `YouTube refused the upload: HTTP 403` | Confirma que a API está ativa (passo 3.5) e que o canal pode enviar vídeos |
| `Could not save the register` | Confirma as permissões do passo 1.3 |
| `no fresh topic found` ou tema desistido | Acrescenta temas mais visuais a `data/topics.txt` |

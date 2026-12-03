# WandeClaw Web (Django)

Versão em Python/Django do WandeClaw. Ela reimplementa o agente e acrescenta uma interface no navegador:

- **Chat** com histórico, skill usada em cada resposta, anexos de PDF e `.md`, gravação de áudio e resposta em voz.
- **Skills** com roteamento automático e cadastro no admin, sincronizadas com `.agents/skills`.
- **LinkedIn:** rascunhos salvos no banco, com edição e publicação depois do seu clique.
- **Telegram:** o mesmo bot do projeto em Node, rodando dentro do Django e com o mesmo histórico da web.
- **Configurações pela web:** provedores, API keys, agente, voz, LinkedIn e Telegram, sem editar o `.env`.
- **Status e manutenção:** página de diagnóstico e backups diários do banco.

Ela usa o `.env` e as skills da raiz do repositório, e importa o histórico do bot em Node.

## Como rodar

### 1. Pré-requisitos

- Python 3.12 ou superior.
- Para voz: `ffmpeg` do sistema e `pip install openai-whisper edge-tts`.
- Um provedor de LLM: uma API key do Gemini, DeepSeek ou Groq, ou o Claude Code ou o OpenCode instalado e autenticado.

### 2. Instalação

Rode os comandos dentro da pasta `web/`.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### 3. Chave secreta

Gere uma chave e coloque em `DJANGO_SECRET_KEY=` no `.env` da raiz. Ela protege a sessão e é a base da criptografia
das API keys salvas pela web, então defina antes de salvar segredos.

```bash
.venv/bin/python -c "import secrets; print(secrets.token_urlsafe(50))"
```

### 4. Banco, usuário e skills

```bash
.venv/bin/python manage.py migrate
.venv/bin/python manage.py createsuperuser
.venv/bin/python manage.py sync_skills           # importa ../.agents/skills
.venv/bin/python manage.py import_wandeclaw_db   # opcional: importa o histórico de ../data/sandecoclaw.db
```

### 5. Execução

```bash
.venv/bin/python manage.py runserver        # http://127.0.0.1:8000/
.venv/bin/python manage.py telegram_bot     # opcional, em outro terminal
```

Abra <http://127.0.0.1:8000/> e entre com o superusuário. Se ainda não houver provedor no `.env`, configure em
**Configurações** e use **Testar** para conferir. O admin fica em <http://127.0.0.1:8000/admin/>.

## Navegação

A barra lateral traz as conversas e o menu: **Posts do LinkedIn** (com o número de rascunhos pendentes), **Status** e,
para administradores, **Configurações** e **Admin**. No rodapé ficam o usuário e o botão **Sair**.

- **No computador**, o botão ao lado de "WandeClaw" esconde o menu, e o ☰ no cabeçalho mostra de novo. A escolha fica
  salva no navegador.
- **No celular**, o menu é uma gaveta: o ☰ abre, e ela fecha ao tocar fora, ao escolher um item ou com Esc.
- **Ctrl+B** mostra ou esconde o menu.

## Chat no navegador

- Cada usuário vê só as próprias conversas. A conversa é criada ao enviar a primeira mensagem, e o título vem dela.
- **Nova conversa** equivale ao `/novo` do bot: o histórico anterior continua salvo, mas sai do contexto.
- Enter envia e Shift+Enter quebra a linha. Enquanto o agente responde, um novo envio fica bloqueado.
- Cada resposta mostra a skill usada. As chamadas de ferramenta aparecem recolhidas entre as mensagens.
- Documentos que o agente entrega no bloco `<arquivo nome="...">` aparecem como anexo, com prévia e botão de baixar.
- Se o provedor falhar, o erro aparece com o botão **Tentar de novo** e não é gravado no histórico.
- O agente usa as últimas `MEMORY_WINDOW_SIZE` mensagens (padrão 20) como contexto.

### Documentos e voz

| Entrada | Tratamento |
|---------|------------|
| 📎 PDF ou `.md` | O texto é extraído e enviado ao agente com a mensagem como legenda, até `MAX_DOCUMENT_MB`. Outros formatos recebem um aviso. |
| 🎙️ Gravação ou arquivo de áudio | É transcrito pelo Whisper local, e a resposta vem também em voz, salvo se a legenda recusar o áudio (ex.: "sem áudio"). Limite: `MAX_AUDIO_MB` (padrão 25). |
| Texto | Frases como "me responde em áudio" ou "fale comigo" pedem resposta em voz. |

Clique no microfone para gravar e clique de novo para enviar. O navegador pede permissão para usar o microfone, e a
gravação só funciona em `localhost` ou HTTPS.

O áudio enviado só existe durante a transcrição. A resposta falada é gravada em MP3 em `data/media/tts/` e servida só
para o dono da conversa. Excluir a conversa apaga os MP3 dela. Se a síntese de voz falhar, a resposta fica só em texto.
Na web não existe o backend `npm` do TTS: qualquer `TTS_BACKEND` usa o CLI `edge-tts`.

A resposta é gerada dentro da própria requisição e pode levar até `LLM_TIMEOUT_MS` (ou `CLI_TIMEOUT_MS` com Claude
Code e OpenCode). Com um servidor de produção como o gunicorn, ajuste o timeout dele para um valor maior que esse.

## Bot do Telegram

```bash
.venv/bin/python manage.py telegram_bot
```

O comando substitui o `npm run dev` do bot em Node. O token e a whitelist vêm das **Configurações** ou do `.env`
(`TELEGRAM_BOT_TOKEN` e `TELEGRAM_ALLOWED_USER_IDS`). **Não rode os dois bots ao mesmo tempo:** o Telegram entrega cada
mensagem a um só processo.

Ele faz o mesmo que o bot em Node: texto, voz, PDF e `.md`, resposta em voz, documentos como arquivo, rascunhos do
LinkedIn com os botões Publicar e Cancelar, e os comandos `/start`, `/novo`, `/skills` e `/status`. Quem não está na
whitelist é ignorado.

A diferença é que tudo fica no banco do Django:

- As skills vêm do banco (rode `sync_skills` antes).
- O histórico é o mesmo da web. Para ver as conversas do Telegram no chat web, vincule o seu ID ao seu usuário em
  **Admin → Telegram → Contas do Telegram**. O vínculo também traz as conversas importadas do bot em Node; sem ele,
  elas aparecem só no admin.
- Os rascunhos do LinkedIn só ganham botões com esse vínculo, porque precisam de um dono. Eles aparecem também em
  **Posts do LinkedIn**, na web, e não expiram.
- Mudar a whitelist pela web vale em poucos segundos. Um token novo só vale depois de reiniciar o comando.
- O servidor web e o bot podem rodar juntos, em dois terminais.

## LinkedIn

Quando o agente usa a skill `post-linkedin`, cada bloco `<linkedin-post>` da resposta vira um **rascunho** salvo no
banco, mostrado no chat e na página **Posts do LinkedIn** (`/linkedin/`).

- **Publicar** pede confirmação e envia ao LinkedIn exatamente o texto que está na tela, sem passar pelo LLM. Só
  aparece com o token e o URN configurados (nas Configurações ou no `.env`) e com o post em até 3.000 caracteres.
- **Editar** muda o texto antes de publicar. **Cancelar** descarta o rascunho.
- Um duplo clique publica uma vez só.
- Se o LinkedIn recusar (token vencido, sem permissão, limite atingido), nada é publicado e o rascunho continua
  disponível.
- Se não houver confirmação (timeout, rede ou erro 5xx), o post pode ter saído. Ele fica como **incerto** e só volta a
  rascunho quando você conferir o perfil e clicar em "Não saiu: voltar a rascunho".
- Na resposta em voz, o texto do post não é lido.
- Excluir a conversa não apaga o histórico de posts.

O token do LinkedIn nunca é repassado ao Claude Code nem ao OpenCode.

## Configurações pela web

A página **Configurações** (`/configuracoes/`, só para administradores) edita quase tudo que está no `.env`:

| Seção | O que configura |
|-------|-----------------|
| Provedores de LLM | Provedor principal, fallback, roteador de skills, API keys e modelos do Gemini, DeepSeek e Groq, timeout |
| Claude Code e OpenCode | Comandos, modelos, ferramentas liberadas, permissões, timeout |
| Agente | Nome, máximo de iterações, tamanho da memória, fuso horário, pasta de trabalho |
| Documentos e voz | Limites de PDF e áudio, Whisper, ffmpeg e voz do edge-tts |
| LinkedIn | Token, URN e versão da API |
| Telegram | Token do bot e IDs autorizados |
| Backups | Quantos backups manter |

- O valor salvo na web **vence o `.env`** e vale na próxima mensagem, no chat e no Telegram, sem reiniciar. Cada campo
  mostra de onde vem o valor (web, `.env` ou padrão) e tem o botão **voltar ao .env**.
- Cada seção é salva inteira: se um campo for inválido, nada da seção é gravado.
- API keys e tokens ficam **criptografados** no banco, com uma chave derivada do `DJANGO_SECRET_KEY`, e nunca voltam
  para a tela: aparecem como "definido · termina em …1234". Campo em branco mantém o valor atual. Se você trocar o
  `DJANGO_SECRET_KEY`, a página avisa e pede para digitar os segredos de novo.
- O botão **Testar** faz uma chamada curta ao provedor escolhido com a configuração já salva.

Ficam só no `.env`, porque o Django precisa delas antes de abrir o banco: `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`,
`DJANGO_ALLOWED_HOSTS`, `DJANGO_DB_PATH`, `DJANGO_MEDIA_ROOT` e `WANDECLAW_ENV_FILE`. O bot em Node continua lendo só
o `.env`.

## Skills

O agente usa as skills **ativas do banco**, relidas a cada mensagem. Um roteador (uma chamada barata ao LLM, com o
provedor do roteador se definido) escolhe no máximo uma skill pela descrição, e as instruções dela entram no system
prompt só naquela resposta.

| Comando | Direção | O que faz |
|---------|---------|-----------|
| `sync_skills` | arquivos → banco | Cria ou atualiza pelo nome. Não apaga skills nem muda o campo "ativa". |
| `sync_skills --export` | banco → arquivos | Grava o `SKILL.md` de cada skill para o bot em Node usar. Só reescreve o que mudou. |

No admin (`/admin/skills/skill/`) dá para criar, editar, ativar e desativar skills, e a ação **Exportar para
.agents/skills** grava as selecionadas em arquivo.

A importação sobrescreve no banco o que você editou no admin, se a skill também existir em arquivo. Exporte antes
de importar quando tiver editado pelo admin.

## Status e manutenção

A página **Status** (`/status/`) mostra o mesmo que o `/status` do bot: provedores, router, skills ativas, LinkedIn,
dependências instaladas, quantas configurações vêm da web e o último backup.

```bash
.venv/bin/python manage.py db_maintenance           # backup se o último tiver mais de 24 h, e VACUUM se compensar
.venv/bin/python manage.py db_maintenance --force   # backup agora
```

O `telegram_bot` roda essa manutenção ao iniciar e a cada 24 h. Os backups ficam em `data/backups/`, e são mantidos os
`DB_BACKUP_KEEP` mais recentes (padrão 7; `0` desativa).

## Importar o histórico do bot em Node

```bash
.venv/bin/python manage.py import_wandeclaw_db
.venv/bin/python manage.py import_wandeclaw_db --path /outro/caminho/sandecoclaw.db
```

A importação abre o banco do bot só para leitura, então pode rodar com o bot ligado. Rodar de novo atualiza os
registros sem duplicar. As conversas importadas aparecem no chat web depois de vincular o seu ID do Telegram (veja
[Bot do Telegram](#bot-do-telegram)).

## Conversar com o agente pelo terminal

```bash
.venv/bin/python manage.py agent_chat "que horas são?"
.venv/bin/python manage.py agent_chat "traduz: bom dia" --provider gemini
```

O comando escolhe a skill como o bot faria, mostra qual foi usada e usa a mesma configuração da web. A resposta não é
gravada no histórico.

## Estrutura

| Pasta | Conteúdo |
|-------|----------|
| `core/` | Configuração do Django, URLs, página de status e backups (`db_maintenance`) |
| `conversations/` | Models `Conversation` e `Message`, memória, telas do chat (HTMX), admin e comando de importação |
| `agent/` | Configuração, system prompt, loop ReAct, ferramentas (data e hora, arquivos no workspace), leitura e roteamento de skills e o `AgentService`, que junta tudo |
| `llm/` | Provedores Gemini, DeepSeek e Groq (API), Claude Code e OpenCode (CLI), fallback e factory |
| `skills/` | Model `Skill`, admin e sincronização com `.agents/skills` |
| `media/` | Extração de PDF e `.md`, transcrição (Whisper) e síntese de voz (edge-tts) |
| `linkedin/` | Cliente da Posts API, model `LinkedInDraft`, publicação, telas e admin |
| `telegram_bot/` | Bot do Telegram (python-telegram-bot), vínculo com usuários do Django e comando `telegram_bot` |
| `settings_store/` | Configurações pela web: catálogo dos campos, valores criptografados e a tela `/configuracoes/` |

## Variáveis de ambiente

A ordem de prioridade é: **Configurações (web)** → variável definida no ambiente → `.env` → padrão. As variáveis do
agente, da voz, do LinkedIn e do Telegram estão no `.env.example` da raiz. Estas são só da versão web:

| Variável | Padrão | Para que serve |
|----------|--------|----------------|
| `DJANGO_SECRET_KEY` | chave de desenvolvimento | Sessões e criptografia dos segredos. Defina sempre |
| `DJANGO_DEBUG` | `1` | `0` desliga o modo debug |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Hosts aceitos, separados por vírgula |
| `DJANGO_DB_PATH` | `data/web.sqlite3` | Banco do Django |
| `DJANGO_MEDIA_ROOT` | `data/media` | Onde ficam os MP3 das respostas faladas |
| `DJANGO_BACKUP_DIR` | `data/backups` | Pasta dos backups do banco do Django |
| `WANDECLAW_ENV_FILE` | `../.env` | Arquivo `.env` lido na inicialização |
| `WANDECLAW_DB_PATH` | `../data/sandecoclaw.db` | Banco do bot em Node usado na importação |
| `SKILLS_DIR` | `../.agents/skills` | Pasta das skills usada pelo `sync_skills` |
| `AGENT_TIME_ZONE` | `America/Sao_Paulo` | Fuso usado no system prompt e na ferramenta de data e hora |
| `MAX_AUDIO_MB` | `25` | Tamanho máximo de um áudio enviado no chat |
| `WANDECLAW_LOG_LEVEL` | `INFO` | Nível do log do agente |

## Testes

```bash
.venv/bin/python manage.py test
```

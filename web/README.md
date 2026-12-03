# WandeClaw Web (Django)

Versão em Python/Django do WandeClaw e trabalho final da disciplina *Framework de Desenvolvimento Web para Consumo
de Modelos Treinados de IA* (UFG). Ela reimplementa o agente e acrescenta uma interface no navegador:

- **Login e cadastro** de usuários, gravados no SQLite.
- **Chat** com histórico, skill usada em cada resposta, anexos de PDF e `.md`, gravação de áudio e resposta em voz.
- **Skills** com roteamento automático, CRUD pela web (Class-Based Views + django-tables2) e sincronização com `.agents/skills`.
- **Painel** com gráficos do Plotly: mensagens por dia, respostas por skill e conversas por canal.
- **LinkedIn:** rascunhos salvos no banco, com edição e publicação depois do seu clique.
- **Telegram:** o mesmo bot do harness em Node, rodando dentro do Django e com o mesmo histórico da web.
- **Configurações pela web:** provedores, API keys, agente, voz, LinkedIn e Telegram, sem editar o `.env`.
- **Status e manutenção:** página de diagnóstico e backups diários do banco.
- **Admin** personalizado, com actions para ativar e desativar skills, encerrar conversas e cancelar rascunhos.

A interface usa **Bootstrap 5** em todas as telas, a partir de um `base.html` com blocos, como nos exemplos de aula.
Ela usa o `.env` e as skills da raiz do repositório, e importa o histórico do harness em Node (`../harness`).

## O que foi visto em aula e onde está no projeto

| Conteúdo da disciplina | Onde está |
|------------------------|-----------|
| Ambiente virtual e `requirements.txt` | `web/.venv` e `web/requirements.txt` (passo 2 abaixo) |
| `startproject` / `startapp`, `settings.py`, `INSTALLED_APPS`, `MIDDLEWARE`, SQLite | projeto `core/` e as apps `accounts`, `conversations`, `skills`, `dashboard`, `linkedin`... |
| Rotas com `include` e `name` | `core/urls.py` inclui o `urls.py` de cada app |
| Views (funções) com `render` e dicionário de contexto | `dashboard/views.py` (`painel`), `accounts/views.py` (`registrar`), `conversations/views.py` |
| Templates, herança com `{% extends %}` e `{% block %}` | `core/templates/base.html` → `layout_app.html` → páginas das apps |
| Arquivos estáticos com `{% load static %}` | `core/static/core/` (CSS, logo, htmx) |
| Bootstrap 5 (`{% bootstrap_css %}`, `{% bootstrap_form %}`, `{% bootstrap_field %}`) | `base.html`, login, cadastro e `skills/skill_form.html` |
| Models, `makemigrations` e `migrate` | `conversations/models.py`, `skills/models.py`, `linkedin/models.py`... |
| ORM: `filter`, `exclude`, `Q` (OR), `values`, `count`, `exists`, `order_by`, `__icontains`, `__gte`, relações com `__` | `skills/views.py` (busca), `dashboard/views.py` (agrupamentos), `accounts/forms.py` (`exists`) |
| CBV `ListView`, `CreateView`, `UpdateView`, `DeleteView` + django-tables2 (`SingleTableMixin`, `LinkColumn`, paginação) | `skills/views.py`, `skills/tables.py`, `/skills/` |
| Permissões (`has_perm`) | `PermissionRequiredMixin` nas views de skills; menu com `perms.skills.view_skill` |
| Admin com `list_display`, `@admin.display` e `@admin.action` | `skills/admin.py`, `conversations/admin.py`, `linkedin/admin.py` |
| Login e logout (`authenticate`/`login`) e cadastro | `/entrar/`, `/sair/`, `accounts/` (`/registrar/`) |
| Upload de arquivos (`multipart/form-data`) | anexos de PDF, `.md` e áudio no chat |
| Gráficos com Plotly (`plot(figura, output_type='div')` + `{{ grafico\|safe }}`) | `dashboard/views.py` e `dashboard/painel.html` |

O pacote de Bootstrap da aula, `django-bootstrap-v5`, só aceita Django < 5. Como o projeto usa Django 6, ele usa o
sucessor mantido, **`django-bootstrap5`**: as tags são as mesmas, só o `{% load %}` muda para `{% load django_bootstrap5 %}`.

## Como rodar

### 1. Pré-requisitos

- Python 3.12 ou superior.
- Para voz: `ffmpeg` do sistema e `pip install openai-whisper edge-tts`.
- Um provedor de LLM: uma API key do Gemini, DeepSeek ou Groq, ou o Claude Code ou o OpenCode instalado e autenticado.

### 2. Instalação

Rode os comandos dentro da pasta `web/`.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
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
.venv/bin/python manage.py createsuperuser          # conta de administrador
.venv/bin/python manage.py sync_skills           # importa ../.agents/skills
.venv/bin/python manage.py import_wandeclaw_db   # opcional: importa o histórico de ../data/wandecoclaw.db
```

### 5. Execução

```bash
.venv/bin/python manage.py runserver        # http://127.0.0.1:8000/
.venv/bin/python manage.py telegram_bot     # opcional, em outro terminal
```

Abra <http://127.0.0.1:8000/> e entre com o superusuário, ou crie uma conta comum em **Criar conta**. Se ainda não houver provedor no `.env`, configure em
**Configurações** e use **Testar** para conferir. O admin fica em <http://127.0.0.1:8000/admin/>.

## Rodar com Docker

O `web/Dockerfile` e o `docker-compose.yml` da raiz sobem a aplicação com **gunicorn**, arquivos estáticos pelo
**WhiteNoise** e `DEBUG=0`. Rode os comandos na **raiz do repositório**.

```bash
cp .env.example .env                 # se ainda não existir; defina DJANGO_SECRET_KEY e um provedor de LLM
docker compose up -d --build         # http://localhost:8000/
docker compose logs -f web
docker compose down
```

Ao iniciar, o container aplica as migrações e importa as skills de `.agents/skills` se o banco ainda não tiver
nenhuma. Depois é só abrir o site e clicar em **Criar conta**.

| Variável (no `.env` ou no ambiente) | Para que serve |
|-------------------------------------|----------------|
| `DJANGO_SECRET_KEY` | Obrigatória: sessões e criptografia das chaves salvas pela web |
| `DJANGO_SUPERUSER_USERNAME`, `DJANGO_SUPERUSER_PASSWORD`, `DJANGO_SUPERUSER_EMAIL` | Criam o administrador no primeiro início |
| `WEB_PORT` | Porta no host (padrão `8000`) |
| `DOCKER_DEBUG` | `1` liga o modo debug no container (padrão `0`) |
| `DJANGO_ALLOWED_HOSTS` / `DJANGO_CSRF_TRUSTED_ORIGINS` | Ajuste ao publicar em outro endereço ou porta (ex.: `https://meu-dominio`) |
| `SYNC_SKILLS` | `auto` (padrão), `1` importa sempre, `0` nunca |
| `WITH_VOICE` | `1` no build instala ffmpeg, Whisper e edge-tts (imagem bem maior) |

O que fica fora do container, montado do repositório:

| Pasta | Conteúdo |
|-------|----------|
| `web/data` | Banco do Django, backups e áudios: o mesmo de quando você roda sem Docker |
| `.agents/skills` | Skills (importadas e exportadas pelo admin) |
| `data` | Banco do harness em Node, para o `import_wandeclaw_db` |
| `workspace` | Pasta de trabalho das ferramentas do agente |

O bot do Telegram é um serviço opcional, com o mesmo banco:

```bash
docker compose --profile telegram up -d --build
```

Não rode ao mesmo tempo o bot do harness em Node, nem outro `telegram_bot`.

Limites da imagem: os provedores por API (Gemini, DeepSeek, Groq) funcionam; **Claude Code e OpenCode não**, porque as
CLIs e o login delas não estão no container. Sem `WITH_VOICE=1`, a transcrição e a resposta em voz ficam desligadas.

## Publicar no Render (gratuito)

O `render.yaml` da raiz é um *Blueprint* do Render: cria o serviço web no plano **Free** com o `web/Dockerfile`.

1. Envie o código para o GitHub (o `render.yaml` precisa estar no branch que será publicado).
2. No [painel do Render](https://dashboard.render.com/), clique em **New → Blueprint** e escolha o repositório.
3. Preencha os valores pedidos: `GEMINI_API_KEY` (ou troque `LLM_PROVIDER` e use a chave de outro provedor por API)
   e os dados do administrador (`DJANGO_SUPERUSER_USERNAME`, `DJANGO_SUPERUSER_EMAIL`, `DJANGO_SUPERUSER_PASSWORD`).
   O `DJANGO_SECRET_KEY` é gerado pelo Render.
4. Clique em **Apply**. O primeiro build leva alguns minutos; o site fica em `https://wandeclaw-web.onrender.com`
   (ou o nome que o Render atribuir).

O Django libera sozinho o endereço `*.onrender.com` (variável `RENDER_EXTERNAL_HOSTNAME`), reconhece o HTTPS do
proxy e só envia cookies por HTTPS.

Limites do plano Free:

- O serviço **dorme após 15 minutos** sem acesso e leva cerca de 1 minuto para acordar: abra o site antes de apresentar.
- O **disco não é persistente**: o SQLite é recriado a cada reinício ou novo deploy. O entrypoint refaz as migrações,
  importa as skills e cria o administrador, mas contas, conversas e o que for salvo em **Configurações** se perdem.
  Coloque as chaves de API nas variáveis de ambiente do Render, não na tela de Configurações.
- O cadastro é aberto: quem tiver o link pode usar a sua chave de API. Use uma chave com limite de gastos e
  desative-a depois da demonstração.

## Contas de usuário

| Página | O que faz |
|--------|-----------|
| `/entrar/` | Login com usuário e senha. Quem já está logado vai direto para o chat. |
| `/registrar/` | Cadastro de uma conta nova: usuário, e-mail e senha com confirmação. A conta é gravada na tabela `auth_user` do SQLite (`data/web.sqlite3`) e já entra logada. |
| `/sair/` | Encerra a sessão. |

- O usuário e o e-mail não podem repetir, e a senha passa pelos validadores do Django (`AUTH_PASSWORD_VALIDATORS`):
  mínimo de 8 caracteres, não pode ser só números, comum demais ou parecida com o usuário. A senha é guardada em hash.
- A conta criada pelo cadastro é **comum**: vê só as próprias conversas e posts e não tem acesso a **Configurações**
  nem ao **Admin**. Para dar acesso de administrador, marque "Membro da equipe" no admin ou use `createsuperuser`.
- O cadastro fica na app `accounts/` (`forms.py`, `views.py`, `urls.py` e o template `registration/registrar.html`).

## Navegação

A barra lateral traz as conversas e o menu: **Painel**, **Skills** (para quem tem a permissão), **Posts do LinkedIn**
(com o número de rascunhos pendentes), **Status** e, para administradores, **Configurações** e **Admin**. No rodapé
ficam o usuário e o botão **Sair**.

- **No computador**, o botão ☰ do cabeçalho esconde e mostra o menu. A escolha fica salva no navegador.
- **No celular**, o menu é um *offcanvas* do Bootstrap: o ☰ abre, e ele fecha ao tocar fora, ao escolher um item ou com Esc.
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

O comando substitui o `npm run dev` do harness em Node. O token e a whitelist vêm das **Configurações** ou do `.env`
(`TELEGRAM_BOT_TOKEN` e `TELEGRAM_ALLOWED_USER_IDS`). **Não rode os dois bots ao mesmo tempo:** o Telegram entrega cada
mensagem a um só processo.

Ele faz o mesmo que o harness em Node: texto, voz, PDF e `.md`, resposta em voz, documentos como arquivo, rascunhos do
LinkedIn com os botões Publicar e Cancelar, e os comandos `/start`, `/novo`, `/skills` e `/status`. Quem não está na
whitelist é ignorado.

A diferença é que tudo fica no banco do Django:

- As skills vêm do banco (rode `sync_skills` antes).
- O histórico é o mesmo da web. Para ver as conversas do Telegram no chat web, vincule o seu ID ao seu usuário em
  **Admin → Telegram → Contas do Telegram**. O vínculo também traz as conversas importadas do harness em Node; sem ele,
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
`DJANGO_ALLOWED_HOSTS`, `DJANGO_DB_PATH`, `DJANGO_MEDIA_ROOT` e `WANDECLAW_ENV_FILE`. O harness em Node continua lendo só
o `.env`.

## Skills

O agente usa as skills **ativas do banco**, relidas a cada mensagem. Um roteador (uma chamada barata ao LLM, com o
provedor do roteador se definido) escolhe no máximo uma skill pela descrição, e as instruções dela entram no system
prompt só naquela resposta.

O roteador recebe a mensagem atual, um trecho da resposta anterior e a skill usada nela (gravada em
`metadata['skill']`). Assim, uma continuação curta, como responder ao ângulo pedido para um post ou dizer "publique",
segue na mesma skill em vez de cair em outra.

| Comando | Direção | O que faz |
|---------|---------|-----------|
| `sync_skills` | arquivos → banco | Cria ou atualiza pelo nome. Não apaga skills nem muda o campo "ativa". |
| `sync_skills --export` | banco → arquivos | Grava o `SKILL.md` de cada skill para o harness em Node usar. Só reescreve o que mudou. |

### Skills pela web (`/skills/`)

CRUD feito com Class-Based Views e django-tables2, no mesmo formato do `pessoa_list`/`pessoa_create`/`pessoa_update`/
`pessoa_delete` da aula:

| Rota | View | Permissão |
|------|------|-----------|
| `/skills/` | `SkillListView` (`SingleTableMixin` + `ListView`, 10 por página, busca e filtro ativas/inativas) | `skills.view_skill` |
| `/skills/nova/` | `SkillCreateView` | `skills.add_skill` |
| `/skills/<id>/editar/` | `SkillUpdateView` | `skills.change_skill` |
| `/skills/<id>/excluir/` | `SkillDeleteView` (confirmação "Sim, exclua!") | `skills.delete_skill` |

Sem a permissão, a página responde 403. O superusuário tem todas; para outro usuário, marque as permissões de
*skill* no admin (**Usuários → Permissões do usuário**).

### Skills no admin

Em `/admin/skills/skill/` dá para criar, editar e filtrar skills. As actions **Ativar skills selecionadas** e
**Desativar skills selecionadas** seguem o `habilitar_pessoas`/`desabilitar_pessoas` da aula, e **Exportar para
.agents/skills** grava as selecionadas em arquivo.

A importação sobrescreve no banco o que você editou no admin, se a skill também existir em arquivo. Exporte antes
de importar quando tiver editado pelo admin.

## Painel (`/painel/`)

Página feita com Plotly, como a `pagina12` da aula: cada gráfico é montado com `plotly.graph_objs` e entregue ao
template com `plot(figura, output_type='div')`.

- Cartões com o total de conversas, mensagens, skills ativas e skills já usadas.
- Linha: mensagens por dia nos últimos 30 dias (`TruncDate` + `values` + `annotate(Count)`).
- Barras: respostas por skill (a skill usada fica em `metadata['skill']` da mensagem).
- Rosca: conversas por canal (web × Telegram).

Cada usuário vê só os próprios dados; administradores veem os de todos.

## Admin

Além do cadastro de cada model, o admin tem:

| Model | Personalização |
|-------|----------------|
| Skill | actions ativar/desativar/exportar, filtro por ativa, busca |
| Conversa | action **Encerrar conversas selecionadas**, colunas `@admin.display` "mensagens", "última skill" e "idade" |
| Rascunho do LinkedIn | action **Cancelar rascunhos selecionados** (só os pendentes) |

## Status e manutenção

A página **Status** (`/status/`) mostra o mesmo que o `/status` do bot: provedores, router, skills ativas, LinkedIn,
dependências instaladas, quantas configurações vêm da web e o último backup.

```bash
.venv/bin/python manage.py db_maintenance           # backup se o último tiver mais de 24 h, e VACUUM se compensar
.venv/bin/python manage.py db_maintenance --force   # backup agora
```

O `telegram_bot` roda essa manutenção ao iniciar e a cada 24 h. Os backups ficam em `data/backups/`, e são mantidos os
`DB_BACKUP_KEEP` mais recentes (padrão 7; `0` desativa).

## Importar o histórico do harness em Node

```bash
.venv/bin/python manage.py import_wandeclaw_db
.venv/bin/python manage.py import_wandeclaw_db --path /outro/caminho/wandecoclaw.db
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
| `core/` | Configuração do Django (`settings.py`, `urls.py`), `base.html` e `layout_app.html`, CSS e logo, página de status, admin e backups (`db_maintenance`) |
| `accounts/` | Cadastro de usuários (`/registrar/`) |
| `dashboard/` | Painel com gráficos do Plotly (`/painel/`) |
| `conversations/` | Models `Conversation` e `Message`, memória, telas do chat (HTMX), admin e comando de importação |
| `agent/` | Configuração, system prompt, loop ReAct, ferramentas (data e hora, arquivos no workspace), leitura e roteamento de skills e o `AgentService`, que junta tudo |
| `llm/` | Provedores Gemini, DeepSeek e Groq (API), Claude Code e OpenCode (CLI), fallback e factory |
| `skills/` | Model `Skill`, CRUD web (CBV + django-tables2), admin e sincronização com `.agents/skills` |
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
| `WANDECLAW_DB_PATH` | `../data/wandecoclaw.db` | Banco do harness em Node usado na importação |
| `SKILLS_DIR` | `../.agents/skills` | Pasta das skills usada pelo `sync_skills` |
| `AGENT_TIME_ZONE` | `America/Sao_Paulo` | Fuso usado no system prompt e na ferramenta de data e hora |
| `MAX_AUDIO_MB` | `25` | Tamanho máximo de um áudio enviado no chat |
| `WANDECLAW_LOG_LEVEL` | `INFO` | Nível do log do agente |

## Testes

```bash
.venv/bin/python manage.py test
```

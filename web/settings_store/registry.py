"""Catálogo das configurações editáveis pela web, na ordem e nos grupos do `.env.example`."""

from dataclasses import dataclass, field

from llm.factory import ProviderFactory

PROVIDERS = ProviderFactory.available_providers()


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    # text | secret | int | bool | choice | multichoice | id_list
    kind: str = 'text'
    help: str = ''
    default: str = ''
    choices: tuple[tuple[str, str], ...] = ()
    min_value: int = 1
    # Valor vazio tem significado próprio (ex.: idioma automático), então pode ser salvo.
    allow_empty: bool = True
    # Mudar exige reiniciar o processo do bot do Telegram.
    restart_bot: bool = False


@dataclass(frozen=True)
class Group:
    slug: str
    title: str
    description: str
    fields: tuple[Field, ...] = field(default_factory=tuple)


def _provider_choices(empty_label: str | None = None) -> tuple[tuple[str, str], ...]:
    options = tuple((name, name) for name in PROVIDERS)
    return ((('', empty_label),) + options) if empty_label else options


GROUPS = (
    Group('llm', 'Provedores de LLM', 'Qual modelo responde, com fallback em cascata se o principal falhar.', (
        Field('LLM_PROVIDER', 'Provedor principal', 'choice', default='gemini', choices=_provider_choices(),
              allow_empty=False),
        Field('LLM_FALLBACK_PROVIDERS', 'Fallback', 'multichoice', choices=_provider_choices(),
              help='Usados em ordem se o principal falhar. Escolha provedores diferentes do principal.'),
        Field('ROUTER_PROVIDER', 'Provedor do roteador de skills', 'choice',
              choices=_provider_choices('o mesmo do principal'),
              help='Uma chamada barata que escolhe a skill de cada mensagem.'),
        Field('GEMINI_API_KEY', 'API key do Gemini', 'secret'),
        Field('GEMINI_MODEL', 'Modelo do Gemini', default='gemini-2.5-flash'),
        Field('DEEPSEEK_API_KEY', 'API key do DeepSeek', 'secret'),
        Field('DEEPSEEK_MODEL', 'Modelo do DeepSeek', default='deepseek-chat'),
        Field('GROQ_API_KEY', 'API key do Groq', 'secret'),
        Field('GROQ_MODEL', 'Modelo do Groq', default='llama-3.3-70b-versatile'),
        Field('LLM_TIMEOUT_MS', 'Timeout por chamada (ms)', 'int', default='120000'),
    )),
    Group('cli', 'Claude Code e OpenCode', 'Provedores que usam o login da própria CLI, sem API key.', (
        Field('CLI_TIMEOUT_MS', 'Timeout das CLIs (ms)', 'int', default='300000'),
        Field('CLAUDE_CODE_COMMAND', 'Comando do Claude Code', default='claude'),
        Field('CLAUDE_CODE_MODEL', 'Modelo do Claude Code', help='sonnet, opus, haiku ou um ID completo. Vazio usa o padrão da CLI.'),
        Field('CLAUDE_CODE_ALLOWED_TOOLS', 'Ferramentas liberadas no Claude Code',
              default='Read,Edit,Write,Glob,Grep,WebSearch,WebFetch', help='Separadas por vírgula. Vazio desliga as ferramentas.'),
        Field('CLAUDE_CODE_PERMISSION_MODE', 'Modo de permissão do Claude Code', default='dontAsk'),
        Field('OPENCODE_COMMAND', 'Comando do OpenCode', default='opencode'),
        Field('OPENCODE_MODEL', 'Modelo do OpenCode', help='Formato provedor/modelo. Vazio usa o padrão da CLI.'),
        Field('OPENCODE_AGENT', 'Agente do OpenCode'),
        Field('OPENCODE_PERMISSIONS', 'Permissões do OpenCode', default='bash=deny,external_directory=deny',
              help='Formato ferramenta=allow|deny, separados por vírgula.'),
        Field('OPENCODE_AUTO_APPROVE', 'Aprovar permissões automaticamente', 'bool', default='false',
              help='Perigoso: aprova tudo que não estiver negado explicitamente.'),
    )),
    Group('agent', 'Agente', 'Nome, limites do raciocínio e memória.', (
        Field('AGENT_NAME', 'Nome do agente', default='WandeClaw', allow_empty=False),
        Field('MAX_ITERATIONS', 'Máximo de iterações por resposta', 'int', default='5'),
        Field('MEMORY_WINDOW_SIZE', 'Mensagens usadas como contexto', 'int', default='20'),
        Field('AGENT_TIME_ZONE', 'Fuso horário', default='America/Sao_Paulo', allow_empty=False,
              help='Ex.: America/Sao_Paulo, America/Manaus, Europe/Lisbon.'),
        Field('WORKSPACE_DIR', 'Pasta de trabalho do agente', default='./workspace',
              help='Relativa à raiz do repositório. É onde as ferramentas de arquivo e as CLIs trabalham.'),
    )),
    Group('media', 'Documentos e voz', 'Limites de anexos, transcrição (Whisper) e síntese de voz (edge-tts).', (
        Field('MAX_DOCUMENT_MB', 'Tamanho máximo de documento (MB)', 'int', default='20'),
        Field('MAX_AUDIO_MB', 'Tamanho máximo de áudio no chat web (MB)', 'int', default='25'),
        Field('WHISPER_BACKEND', 'Whisper', 'choice', default='openai', allow_empty=False,
              choices=(('openai', 'openai-whisper (CLI whisper)'), ('cpp', 'whisper.cpp (whisper-cli)'))),
        Field('WHISPER_COMMAND', 'Comando do Whisper', default='whisper'),
        Field('WHISPER_MODEL', 'Modelo do Whisper', default='base',
              help='No whisper.cpp, é o caminho do arquivo .bin do modelo.'),
        Field('WHISPER_LANGUAGE', 'Idioma da transcrição', default='pt', help='Vazio detecta o idioma automaticamente.'),
        Field('WHISPER_TIMEOUT_MS', 'Timeout da transcrição (ms)', 'int', default='60000'),
        Field('FFMPEG_PATH', 'Comando do ffmpeg', default='ffmpeg'),
        Field('TTS_COMMAND', 'Comando do edge-tts', default='edge-tts'),
        Field('TTS_VOICE', 'Voz da resposta falada', default='pt-BR-ThalitaMultilingualNeural'),
        Field('TTS_TIMEOUT_MS', 'Timeout da síntese de voz (ms)', 'int', default='60000'),
    )),
    Group('linkedin', 'LinkedIn', 'Sem token e URN, os rascunhos aparecem sem o botão Publicar. O token vence em 60 dias.', (
        Field('LINKEDIN_ACCESS_TOKEN', 'Access token', 'secret'),
        Field('LINKEDIN_PERSON_URN', 'URN da pessoa', help='Formato urn:li:person:XXXX.'),
        Field('LINKEDIN_API_VERSION', 'Versão da API', default='202610'),
    )),
    Group('telegram', 'Telegram', 'O token só vale depois de reiniciar o manage.py telegram_bot. A whitelist vale na hora.', (
        Field('TELEGRAM_BOT_TOKEN', 'Token do bot', 'secret', restart_bot=True, help='Criado no @BotFather.'),
        Field('TELEGRAM_ALLOWED_USER_IDS', 'IDs autorizados (whitelist)', 'id_list',
              help='IDs numéricos separados por vírgula. Descubra o seu com o @userinfobot.'),
    )),
    Group('backups', 'Backups', 'Backups diários do banco do Django (manage.py db_maintenance e o bot do Telegram).', (
        Field('DB_BACKUP_KEEP', 'Backups mantidos', 'int', default='7', min_value=0, help='0 desativa os backups.'),
    )),
)

FIELDS = {item.key: item for group in GROUPS for item in group.fields}
GROUPS_BY_SLUG = {group.slug: group for group in GROUPS}

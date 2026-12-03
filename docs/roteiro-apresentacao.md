# Roteiro de apresentação do WandeClaw

**Duração:** até 1 minuto (cerca de 120 palavras, em ritmo de 140 palavras por minuto).

| Tempo | Fala | Na tela |
|-------|------|---------|
| 0–10s | "E se o seu assistente de IA rodasse no seu computador e você falasse com ele pelo Telegram? Esse é o WandeClaw." | Conversa com o bot aberta no Telegram |
| 10–25s | "Você manda texto, áudio ou PDF. Ele transcreve a voz localmente, guarda o histórico em SQLite na sua máquina e escolhe sozinho a skill certa: revisar texto, traduzir, fazer fichamento ou criar flashcards." | Envio de um áudio e a resposta do bot |
| 25–36s | "Por exemplo, peço um post para o LinkedIn. Ele escreve o rascunho e mostra os botões Publicar e Cancelar. Nada sai sem o meu clique." | Rascunho do post com os dois botões |
| 36–48s | "Você também escolhe o modelo: Gemini, DeepSeek, Groq, Claude Code ou OpenCode, com fallback se um falhar. E só quem está na whitelist é atendido." | Resposta do comando `/status` |
| 48–55s | "WandeClaw: seu agente pessoal, no seu computador, sob o seu controle. Obrigado!" | Nome do projeto e link do repositório |

Os 5 segundos finais ficam de folga para pausas.

## Antes de apresentar

- Deixe o bot rodando (`cd harness && npm run dev`, ou `cd web && .venv/bin/python manage.py telegram_bot`) e faça
  um teste com `/status`.
- Para mostrar a versão web: `cd web && .venv/bin/python manage.py runserver` e abra <http://127.0.0.1:8000/>.
- Grave a demonstração com antecedência, porque a resposta do modelo pode demorar mais que o tempo do roteiro.
- Na demonstração do LinkedIn, clique em **Cancelar**, ou o post será publicado de verdade.

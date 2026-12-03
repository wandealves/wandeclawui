# Imagem da aplicação web (Django) do WandeClaw.
# O contexto de build é a RAIZ do repositório (veja docker-compose.yml), porque a web usa as skills de .agents/.
# Dentro do container a estrutura do repositório se repete: /app/web (código), /app/.agents/skills, /app/data.

FROM python:3.14-slim

# WITH_VOICE=1 instala ffmpeg, Whisper e edge-tts (áudio no chat). Deixa a imagem bem maior (PyTorch).
ARG WITH_VOICE=0
# Mesmo UID/GID do usuário do host, para gravar nas pastas montadas (web/data, workspace).
ARG UID=1000
ARG GID=1000

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DJANGO_DEBUG=0

WORKDIR /app/web

COPY web/requirements.txt /app/web/requirements.txt
RUN pip install -r requirements.txt \
    && if [ "$WITH_VOICE" = "1" ]; then \
         apt-get update \
         && apt-get install -y --no-install-recommends ffmpeg \
         && rm -rf /var/lib/apt/lists/* \
         && pip install openai-whisper edge-tts; \
       fi

RUN groupadd --gid "$GID" app && useradd --uid "$UID" --gid "$GID" --create-home --shell /usr/sbin/nologin app

COPY .agents/skills /app/.agents/skills
COPY web /app/web
COPY web/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

# collectstatic só precisa de uma chave qualquer; a real vem do .env na execução.
RUN DJANGO_SECRET_KEY=build-only python manage.py collectstatic --noinput -v0 \
    && mkdir -p /app/web/data /app/data /app/workspace /app/tmp \
    && chown -R app:app /app \
    && chmod +x /usr/local/bin/docker-entrypoint.sh

USER app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/entrar/', timeout=4)"

ENTRYPOINT ["docker-entrypoint.sh"]
# O timeout do gunicorn precisa ser maior que o do LLM (LLM_TIMEOUT_MS / CLI_TIMEOUT_MS): a resposta é gerada na requisição.
# PORT é definida por plataformas como o Render; WEB_CONCURRENCY ajusta o número de processos (padrão 2).
CMD exec gunicorn core.wsgi:application --bind "0.0.0.0:${PORT:-8000}" --workers "${WEB_CONCURRENCY:-2}" \
    --threads 4 --timeout 300 --access-logfile -

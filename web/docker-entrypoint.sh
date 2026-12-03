#!/bin/sh
# Prepara o banco antes de iniciar o processo do container (gunicorn ou telegram_bot).
set -e

if [ "${SKIP_MIGRATE:-0}" != "1" ]; then
  python manage.py migrate --noinput

  # Importa as skills de .agents/skills só quando o banco ainda não tem nenhuma (não sobrescreve edições feitas na web).
  # SYNC_SKILLS=1 força a importação a cada início; SYNC_SKILLS=0 nunca importa.
  case "${SYNC_SKILLS:-auto}" in
    1) python manage.py sync_skills ;;
    auto)
      if [ "$(python manage.py shell -c 'from skills.models import Skill; print(Skill.objects.count())' 2>/dev/null | tail -n 1)" = "0" ]; then
        python manage.py sync_skills
      fi ;;
  esac

  # Superusuário opcional: defina DJANGO_SUPERUSER_USERNAME, DJANGO_SUPERUSER_PASSWORD e DJANGO_SUPERUSER_EMAIL.
  if [ -n "${DJANGO_SUPERUSER_USERNAME:-}" ] && [ -n "${DJANGO_SUPERUSER_PASSWORD:-}" ]; then
    python manage.py createsuperuser --noinput 2>/dev/null || true
  fi
fi

exec "$@"

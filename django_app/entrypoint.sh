#!/bin/sh
set -e

echo "Esperando a que Postgres esté listo en ${POSTGRES_HOST:-db}:${POSTGRES_PORT:-5432}..."
until pg_isready -h "${POSTGRES_HOST:-db}" -p "${POSTGRES_PORT:-5432}" -U "${POSTGRES_USER:-labuser}" >/dev/null 2>&1; do
  sleep 2
done
echo "Postgres disponible."

python manage.py migrate --noinput
python manage.py bootstrap_readonly_role
python manage.py seed_data

echo "Arrancando servidor MCP en el puerto 8001..."
python manage.py runmcp &

echo "Arrancando chat web (Django) en el puerto 8000..."
exec python manage.py runserver 0.0.0.0:8000

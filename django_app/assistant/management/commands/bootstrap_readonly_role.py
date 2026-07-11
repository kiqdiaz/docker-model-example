from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import connection


class Command(BaseCommand):
    help = (
        "Crea (si no existe) el rol de PostgreSQL de solo lectura usado por las "
        "herramientas del MCP para ejecutar SQL generado por el LLM de forma segura."
    )

    def handle(self, *args, **options):
        ro = settings.READONLY_DB
        db_name = connection.settings_dict["NAME"]
        role = ro["USER"]

        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [role])
            if cursor.fetchone():
                self.stdout.write(f"El rol '{role}' ya existe.")
            else:
                cursor.execute(
                    f'CREATE ROLE "{role}" LOGIN PASSWORD %s', [ro["PASSWORD"]]
                )
                self.stdout.write(self.style.SUCCESS(f"Rol '{role}' creado."))

            cursor.execute(f'GRANT CONNECT ON DATABASE "{db_name}" TO "{role}"')
            cursor.execute(f'GRANT USAGE ON SCHEMA public TO "{role}"')
            cursor.execute(f'GRANT SELECT ON ALL TABLES IN SCHEMA public TO "{role}"')
            cursor.execute(
                f'ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO "{role}"'
            )

        self.stdout.write(self.style.SUCCESS(f"Permisos de solo lectura aplicados a '{role}'."))

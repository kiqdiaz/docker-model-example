from django.core.management.base import BaseCommand

from assistant.mcp_server import mcp


class Command(BaseCommand):
    help = "Arranca el servidor MCP (streamable-http) en el puerto 8001."

    def handle(self, *args, **options):
        self.stdout.write(self.style.SUCCESS("Servidor MCP escuchando en 0.0.0.0:8001/mcp"))
        mcp.run(transport="streamable-http")

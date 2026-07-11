"""
Servidor MCP (Model Context Protocol) que expone la base de datos de la
tienda como herramientas de solo lectura. Se ejecuta vía `python manage.py
runmcp` con transporte streamable-http, escuchando en el puerto 8001.

Cualquier cliente MCP (Claude Desktop, MCP Inspector, Claude Code, etc.)
puede conectarse a http://<host>:8001/mcp y usar estas herramientas.
"""
from mcp.server.fastmcp import FastMCP

from assistant import db_tools

mcp = FastMCP("postgres-shop-lab", host="0.0.0.0", port=8001)


@mcp.tool()
def list_tables() -> list[dict]:
    """Lista las tablas de la base de datos de la tienda junto con su número de filas."""
    return db_tools.list_tables()


@mcp.tool()
def describe_table(table_name: str) -> list[dict]:
    """Devuelve las columnas y tipos de datos de una tabla (usar un nombre devuelto por list_tables)."""
    return db_tools.describe_table(table_name)


@mcp.tool()
def run_sql_query(sql: str) -> dict:
    """
    Ejecuta una consulta SQL SELECT de solo lectura contra la base de datos y devuelve
    columnas y filas (máximo 200 filas). Cualquier sentencia que no sea SELECT es rechazada.
    """
    return db_tools.run_sql_query(sql)

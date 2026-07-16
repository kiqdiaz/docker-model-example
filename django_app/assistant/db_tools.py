"""
Herramientas de acceso a datos usadas por el chat web: listar tablas,
describir su esquema y ejecutar el SQL generado por el LLM. Toda ejecución de
SQL pasa por `run_sql_query`, que fuerza una conexión de solo lectura con un
rol de PostgreSQL sin permisos de escritura (defensa en profundidad, además
de la validación del texto de la consulta).
"""
import re

import psycopg2
import psycopg2.extras
from django.conf import settings
from django.db import connection

MAX_ROWS = 200

_SELECT_PATTERN = re.compile(r"^\s*select\b", re.IGNORECASE)
_FORBIDDEN_KEYWORDS = (
    "insert", "update", "delete", "drop", "alter", "create",
    "grant", "revoke", "truncate", "copy", "call", "vacuum",
)


class UnsafeQueryError(Exception):
    """La consulta generada no es un SELECT de solo lectura seguro."""


def _readonly_connection():
    ro = settings.READONLY_DB
    return psycopg2.connect(
        dbname=ro["NAME"], user=ro["USER"], password=ro["PASSWORD"],
        host=ro["HOST"], port=ro["PORT"],
    )


def list_tables():
    """Lista las tablas de negocio (excluye tablas internas de Django/auth) con su conteo de filas."""
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT table_name FROM information_schema.tables
            WHERE table_schema = 'public'
              AND table_name NOT LIKE 'django\_%'
              AND table_name NOT LIKE 'auth\_%'
            ORDER BY table_name
            """
        )
        tables = [row[0] for row in cur.fetchall()]

    result = []
    conn = _readonly_connection()
    try:
        with conn.cursor() as cur:
            for table in tables:
                cur.execute(f'SELECT count(*) FROM "{table}"')
                result.append({"table": table, "rows": cur.fetchone()[0]})
    finally:
        conn.close()
    return result


def describe_table(table_name: str):
    """Devuelve columnas y tipos de una tabla. Valida que la tabla exista antes de consultarla."""
    valid_tables = {t["table"] for t in list_tables()}
    if table_name not in valid_tables:
        raise ValueError(f"Tabla desconocida: {table_name}")

    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT column_name, data_type, is_nullable
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = %s
            ORDER BY ordinal_position
            """,
            [table_name],
        )
        return [
            {"column": row[0], "type": row[1], "nullable": row[2] == "YES"}
            for row in cur.fetchall()
        ]


def build_schema_text() -> str:
    """Arma una descripción compacta del esquema para incluir en el prompt del LLM."""
    lines = []
    for t in list_tables():
        cols = describe_table(t["table"])
        col_desc = ", ".join(f'{c["column"]} ({c["type"]})' for c in cols)
        lines.append(f'- {t["table"]} [{t["rows"]} filas]: {col_desc}')
    return "\n".join(lines)


def _validate_select(sql: str) -> str:
    stripped = sql.strip().rstrip(";").strip()
    if not stripped:
        raise UnsafeQueryError("La consulta está vacía.")
    if ";" in stripped:
        raise UnsafeQueryError("Solo se permite una única sentencia SQL.")
    if not _SELECT_PATTERN.match(stripped):
        raise UnsafeQueryError("Solo se permiten consultas SELECT.")
    lowered = stripped.lower()
    for keyword in _FORBIDDEN_KEYWORDS:
        if re.search(rf"\b{keyword}\b", lowered):
            raise UnsafeQueryError(f"Palabra clave no permitida: {keyword}")
    return stripped


def run_sql_query(sql: str) -> dict:
    """Ejecuta una consulta SELECT de solo lectura y devuelve columnas + filas (máx. MAX_ROWS)."""
    stripped = _validate_select(sql)

    conn = _readonly_connection()
    try:
        conn.set_session(readonly=True, autocommit=False)
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("SET LOCAL statement_timeout = '5000ms'")
            cur.execute(stripped)
            rows = cur.fetchmany(MAX_ROWS)
            columns = [desc[0] for desc in cur.description] if cur.description else []
        conn.rollback()  # solo lectura: nunca hay nada que confirmar
    finally:
        conn.close()

    return {"columns": columns, "rows": [dict(r) for r in rows], "sql": stripped}

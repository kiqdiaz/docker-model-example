"""
Cliente hacia el LLM servido por Docker Model Runner a través de su API
compatible con OpenAI. Se usa en dos pasos: (1) texto -> SQL y (2) filas -> respuesta en lenguaje natural.
"""
import json
import re

from django.conf import settings
from openai import OpenAI

_client = None

SQL_SYSTEM_PROMPT = """Eres un asistente experto en PostgreSQL. Se te da el esquema de una base de \
datos y una pregunta en lenguaje natural. Responde ÚNICAMENTE con una sentencia SQL SELECT válida, \
sin explicaciones ni markdown. Usa solo las tablas y columnas listadas en el esquema. Si la pregunta \
requiere agregaciones (sumas, promedios, conteos, máximos) útilizalas con GROUP BY cuando corresponda. \
Si no se especifica un límite y la consulta puede devolver muchas filas, agrega LIMIT 50.

Esquema disponible:
{schema}
"""

ANSWER_SYSTEM_PROMPT = """Eres un asistente de datos que responde preguntas de negocio en español, de \
forma clara y breve, basándote ÚNICAMENTE en los resultados de la consulta SQL proporcionados. No \
inventes datos que no estén en los resultados. Si los resultados están vacíos, dilo explícitamente."""


def get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(base_url=settings.LLM_BASE_URL, api_key="docker-model-runner")
    return _client


def _extract_sql(text: str) -> str:
    text = (text or "").strip()
    # Modelos de razonamiento (p. ej. deepseek-r1-distill) anteponen un bloque
    # <think>...</think> con su cadena de pensamiento antes de la respuesta final.
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE).strip()
    fence = re.search(r"```(?:sql)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if fence:
        text = fence.group(1).strip()
    return text.strip().rstrip(";").strip()


def generate_sql(question: str, schema_text: str) -> str:
    client = get_client()
    response = client.chat.completions.create(
        model=settings.LLM_MODEL_NAME,
        temperature=0,
        messages=[
            {"role": "system", "content": SQL_SYSTEM_PROMPT.format(schema=schema_text)},
            {"role": "user", "content": question},
        ],
    )
    return _extract_sql(response.choices[0].message.content)


def explain_results(question: str, sql: str, columns, rows) -> str:
    client = get_client()
    payload = {"pregunta": question, "sql_ejecutado": sql, "columnas": columns, "filas": rows}
    response = client.chat.completions.create(
        model=settings.LLM_MODEL_NAME,
        temperature=0.2,
        messages=[
            {"role": "system", "content": ANSWER_SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(payload, default=str, ensure_ascii=False)},
        ],
    )
    return response.choices[0].message.content or ""

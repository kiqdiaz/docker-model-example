import json
import logging

from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from . import db_tools, llm_client

logger = logging.getLogger(__name__)


@ensure_csrf_cookie
def chat_view(request):
    return render(request, "assistant/chat.html")


@require_POST
def api_chat(request):
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Cuerpo JSON inválido."}, status=400)

    question = (payload.get("message") or "").strip()
    logger.warning("Pregunta recibida: %s", question)
    if not question:
        return JsonResponse({"error": "El mensaje no puede estar vacío."}, status=400)

    schema_text = db_tools.build_schema_text()

    try:
        sql = llm_client.generate_sql(question, schema_text)
        logger.warning("SQL generado: %s", sql)
    except Exception:
        logger.exception("Error generando SQL a partir de la pregunta: %s", question)
        return JsonResponse({"error": "No se pudo contactar al LLM (Docker Model Runner)."}, status=502)

    try:
        result = db_tools.run_sql_query(sql)
    except db_tools.UnsafeQueryError as exc:
        return JsonResponse(
            {"error": f"El modelo generó una consulta no permitida: {exc}", "sql": sql}, status=400
        )
    except Exception:
        logger.exception("Error ejecutando SQL generado: %s", sql)
        return JsonResponse({"error": "La consulta generada falló al ejecutarse.", "sql": sql}, status=502)

    try:
        answer = llm_client.explain_results(question, result["sql"], result["columns"], result["rows"])
    except Exception:
        logger.exception("Error generando respuesta en lenguaje natural")
        answer = "Se ejecutó la consulta correctamente, pero no se pudo generar una respuesta en lenguaje natural."

    return JsonResponse(
        {
            "answer": answer,
            "sql": result["sql"],
            "columns": result["columns"],
            "rows": result["rows"][:20],
        }
    )

# Lab: Django + Postgres + Docker Model Runner + MCP

Laboratorio de tres contenedores para experimentar con **Docker Model Runner**
(LLMs locales de bajos recursos) conectado a una base de datos vía un
**servidor MCP (Model Context Protocol)**, con un chat web construido en
**Django** que traduce preguntas en lenguaje natural a SQL, las ejecuta y
responde con los resultados.

```
┌─────────────────────┐      ┌──────────────────────┐      ┌───────────────────────┐
│   db (postgres:16)  │◄────►│  web (Django)         │◄────►│  Docker Model Runner   │
│                      │      │  - Chat web  :8000    │      │  (gestionado por el    │
│  esquema "tienda":   │      │  - Servidor MCP :8001 │      │  motor de Docker, no   │
│  category, product,  │      │                       │      │  un contenedor normal) │
│  customer, order,    │      │  usa un rol de sólo    │      │  modelo: ai/deepseek-  │
│  order_item          │      │  lectura para el SQL   │      │  r1-distill-llama      │
│                      │      │  generado por el LLM   │      │  (tag 8B-Q4_K_M)       │
└─────────────────────┘      └──────────────────────┘      └───────────────────────┘
```

## ¿Qué hace este lab?

1. **`db`**: Postgres con un esquema de tienda (categorías, productos,
   clientes, órdenes y artículos de orden) poblado con datos dummy
   reproducibles.
2. **`web`**: una app Django que expone dos cosas desde el mismo contenedor:
   - Un **chat web** (`http://localhost:8000/`) donde escribes preguntas en
     español. El backend le pide al LLM que traduzca la pregunta a SQL
     (`SELECT` de solo lectura), ejecuta esa consulta contra Postgres, y le
     pide al LLM que redacte la respuesta a partir de las filas obtenidas.
   - Un **servidor MCP** (`http://localhost:8001/mcp`, transporte
     *streamable-http*) que expone las mismas herramientas
     (`list_tables`, `describe_table`, `run_sql_query`) para que cualquier
     cliente MCP (Claude Desktop, Claude Code, MCP Inspector, etc.) pueda
     consultarlas directamente, sin pasar por el chat.
3. **Docker Model Runner**: sirve un modelo (por defecto
   `ai/deepseek-r1-distill-llama:8B-Q4_K_M`) vía una API compatible con
   OpenAI. No corre como un servicio normal de `docker-compose` sino como una
   integración nativa del motor de Docker (ver más abajo), que es la forma
   soportada de usarlo desde Compose.

   Hay tres niveles de tamaño/recursos según cuánto quieras invertir:
   - `ai/smollm2:360M-Q4_K_M` (~360M parámetros, ~300 MB / ~1 GB RAM): existe
     pero en la práctica no sigue bien la instrucción "responde solo con SQL"
     (ver Troubleshooting).
   - `ai/llama3.2:1B-Q8_0` (~1B parámetros, ~1.3 GB en disco / ~2 GB RAM
     libre): el mínimo recomendado para un flujo texto→SQL confiable con muy
     pocos recursos.
   - `ai/deepseek-r1-distill-llama:8B-Q4_K_M` (~8B parámetros, ~4.6 GB en
     disco / ~6-8 GB RAM libre recomendada): **default de este lab**. Es un
     modelo de *razonamiento* — antepone un bloque `<think>...</think>` con
     su cadena de pensamiento antes de la respuesta final (el código de
     extracción de SQL en `assistant/llm_client.py::_extract_sql` ya lo
     descarta) — y en la práctica sigue mejor la instrucción de formato, a
     costa de ser más lento y de requerir más RAM. Docker también publica un
     tag `70B-*` (~37-40 GB en disco / ~40-48 GB RAM), pero no es viable en
     una laptop de desarrollo típica.

La ejecución de SQL generado por el modelo pasa siempre por un **rol de
Postgres de solo lectura** (`mcp_readonly`), distinto del usuario admin de
Django, y por un validador que solo permite una única sentencia `SELECT`
(sin `INSERT`/`UPDATE`/`DELETE`/`DROP`/etc.). Es defensa en profundidad para
cuando el LLM (sobre todo uno pequeño) alucine una consulta destructiva.

## Requisitos previos

- Docker Desktop **4.41+** (o Docker Engine reciente en Linux) con
  **Docker Model Runner** habilitado. Actívalo con:

  ```bash
  docker desktop enable model-runner --tcp=12434
  ```

  En Linux sin Docker Desktop, revisa la documentación oficial de Docker
  para instalar el plugin `docker-model-plugin`; la sintaxis puede variar
  según tu versión.

- Docker Compose v2.38+ (para que la clave `models:` de `docker-compose.yml`
  funcione). Verifica con `docker compose version`.

- Al menos ~6-8 GB libres de RAM y ~5 GB de disco para el modelo por defecto
  (`ai/deepseek-r1-distill-llama:8B-Q4_K_M`, ~4.6 GB) más las imágenes de
  Postgres/Django. Si tu máquina es más limitada, cambia `LLM_MODEL` en
  `.env` a `ai/llama3.2:1B-Q8_0` (~1.3 GB en disco, ~2 GB RAM libre bastan).

> **Nota sobre versiones**: la integración de Model Runner con Compose es
> relativamente nueva y su sintaxis exacta (`models:`, `endpoint_var`,
> `model_var`) puede cambiar entre versiones de Docker. Si `docker compose up`
> falla señalando la clave `models`, usa el **fallback manual** descrito en la
> sección de Troubleshooting.

## Puesta en marcha

```bash
# 1. Clona/entra al proyecto y copia las variables de entorno
cp .env.example .env

# 2. (Opcional pero recomendado) descarga el modelo de antemano para que el
#    primer arranque no se quede esperando la descarga (~4.6 GB)
docker model pull ai/deepseek-r1-distill-llama:8B-Q4_K_M

# 3. Verifica que el modelo responde antes de meter Django en la ecuación
docker model run ai/deepseek-r1-distill-llama:8B-Q4_K_M "Responde solo con OK"

# 4. Levanta los tres componentes
docker compose up --build
```

Al terminar de arrancar deberías ver en los logs:
- `db`: `database system is ready to accept connections`
- `web`: migraciones aplicadas, el rol `mcp_readonly` creado, el seed de
  datos ejecutado, `Servidor MCP escuchando en 0.0.0.0:8001/mcp` y el
  `runserver` de Django en el `0.0.0.0:8000`.

Abre **http://localhost:8000/** para el chat.

### Verificar cada pieza por separado

```bash
# Postgres: contar filas de una tabla
docker compose exec db psql -U labuser -d labdb -c "SELECT count(*) FROM shop_product;"

# Django admin (usuario admin, opcional)
docker compose exec web python manage.py createsuperuser

# Servidor MCP con el inspector oficial (requiere Node.js en tu máquina)
npx @modelcontextprotocol/inspector http://localhost:8001/mcp
```

### Conectar un cliente MCP externo (p. ej. Claude Desktop)

Añade en la configuración de Claude Desktop (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "postgres-shop-lab": {
      "url": "http://localhost:8001/mcp"
    }
  }
}
```

Reinicia Claude Desktop y deberías ver las herramientas `list_tables`,
`describe_table` y `run_sql_query` disponibles para usarlas en una
conversación.

## El esquema de datos (dummy)

| Tabla                | Descripción                                              |
|-----------------------|-----------------------------------------------------------|
| `shop_category`      | 8 categorías (Electrónica, Hogar, Ropa, Deportes, ...)     |
| `shop_product`        | 80 productos con precio, stock y categoría                |
| `shop_customer`        | 30 clientes con país y fecha de registro                  |
| `shop_order`          | 150 órdenes con fecha y estado (pendiente/pagada/enviada/cancelada) |
| `shop_orderitem`      | ~1-5 artículos por orden, con cantidad y precio unitario   |

Los datos se generan de forma determinista (semilla fija) la primera vez que
arranca el contenedor `web`, vía `python manage.py seed_data`. Si borras el
volumen `db_data` (`docker compose down -v`), se regenerarán al volver a
levantar el stack.

## Ejercicios para consultar el MCP

Puedes resolverlos desde el **chat web** (http://localhost:8000/) o
conectando un cliente MCP directamente al puerto **8001** (Claude Desktop,
MCP Inspector, etc.) e invocando `run_sql_query` a mano. Están ordenados de
menor a mayor dificultad para el LLM pequeño.

**Nivel 1 — Consultas directas**
1. ¿Cuántos productos hay en la categoría "Deportes"?
2. Lista los nombres y correos de los clientes de Chile.
3. ¿Cuál es el producto más caro de toda la tienda?

**Nivel 2 — Filtros y ordenamiento**
4. ¿Cuáles son las 5 órdenes más recientes y su estado?
5. ¿Qué productos tienen menos de 10 unidades en stock?
6. Lista los clientes que se registraron en los últimos 90 días.

**Nivel 3 — Agregaciones y joins**
7. ¿Cuál es el ingreso total (cantidad × precio unitario) de las órdenes con
   estado "paid"?
8. ¿Cuántas órdenes tiene cada cliente? Muestra los 5 clientes con más
   órdenes.
9. ¿Cuál es el ticket promedio (monto total) por orden?
10. ¿Cuál es la categoría que más ingresos ha generado?

**Nivel 4 — Retan al modelo pequeño (buen material de discusión)**
11. ¿Cuál es el segundo producto más vendido por cantidad? (requiere
    `ORDER BY ... LIMIT 1 OFFSET 1`, algo con lo que los modelos muy
    pequeños suelen fallar).
12. Compara, mes a mes de los últimos 6 meses, el número de órdenes
    canceladas contra las enviadas.
13. ¿Qué cliente ha gastado más dinero en total y en qué categoría gastó
    más?

Cuando el modelo falle o alucine una columna que no existe, es un buen
punto de partida para discutir: ¿el prompt de esquema (`build_schema_text`
en `assistant/db_tools.py`) da suficiente contexto? ¿Ayuda subir el modelo a
uno más grande (`ai/deepseek-r1-distill-llama:8B-Q4_K_M`, el default, o
`ai/qwen2.5:1.5B`)? ¿Ayuda dar ejemplos de consultas (few-shot) en el prompt?

**Nivel 5 — Ejercicios de extensión del lab**
14. Agrega una nueva herramienta MCP (`top_customers_by_spend`) en
    `assistant/mcp_server.py` que no dependa de que el LLM escriba el SQL
    correcto, sino que ejecute una consulta ya optimizada — compara la
    fiabilidad contra dejar que el modelo genere el SQL libremente.
15. Cambia el chat para que, en lugar de llamar directamente a
    `assistant/db_tools.py`, actúe como **cliente MCP** real (usando el SDK
    `mcp` para conectarse a `http://localhost:8001/mcp`) en vez de invocar
    las funciones Python en el mismo proceso. Es el mismo resultado, pero
    ejercita el protocolo MCP de punta a punta.
16. Compara modelos cambiando `LLM_MODEL` en `.env` (y volviendo a levantar
    `web`): prueba `ai/smollm2:360M-Q4_K_M` (demasiado pequeño — probablemente
    ni siquiera genere SQL válido), `ai/llama3.2:1B-Q8_0` (mínimo confiable,
    muy pocos recursos), el default de este lab
    `ai/deepseek-r1-distill-llama:8B-Q4_K_M` (modelo de razonamiento, más
    lento pero sigue mejor el formato), y algo intermedio como
    `ai/qwen2.5:1.5B` o `ai/gemma3:1B`. Anota en qué nivel de dificultad (1 a
    4) empieza a fallar cada uno, y compara el tiempo de respuesta del modelo
    de razonamiento contra los demás.

## Troubleshooting

- **`docker model pull` responde `404 Not Found: Model not found`**: el tag
  que escribiste no existe en el catálogo — los modelos del namespace `ai/`
  casi nunca tienen un tag "desnudo" como `1B`, sino con el sufijo de
  cuantización (`1B-Q8_0`, `1B-Q4_0`, `3B-F16`, etc.). No lo adivines: consulta
  los tags reales antes de tirar del modelo, por ejemplo para `ai/llama3.2`:
  ```bash
  curl -s "https://hub.docker.com/v2/repositories/ai/llama3.2/tags?page_size=100" \
    | grep -o '"name":"[^"]*"'
  ```
  Cambia `llama3.2` por el nombre del modelo que quieras revisar (`qwen2.5`,
  `gemma3`, `smollm2`, etc.). Así confirmas el tag exacto sin prueba y error.

- **`docker compose up` falla con un error sobre la clave `models`**: tu
  versión de Docker Compose no soporta esta integración todavía. Comenta el
  bloque `models:` (tanto el de nivel de servicio como el de nivel raíz) en
  `docker-compose.yml`, descomenta las líneas `LLM_URL` / `LLM_MODEL` en el
  bloque `environment:` del servicio `web`, y asegúrate de haber habilitado
  Model Runner manualmente (`docker desktop enable model-runner --tcp=12434`)
  y de haber hecho `docker model pull <modelo>` antes de levantar el stack.

- **El chat responde "No se pudo contactar al LLM"**: confirma que Model
  Runner está corriendo y accesible:
  ```bash
  curl http://localhost:12434/engines/llama.cpp/v1/models
  ```
  Si el contenedor `web` no puede resolver `model-runner.docker.internal`
  (típico en Docker Engine puro sobre Linux sin Docker Desktop), usa la IP
  del host o revisa la documentación de Docker Model Runner para tu
  plataforma.

- **El modelo genera SQL inválido, con columnas inventadas, o directamente no
  genera SQL** (p. ej. responde con una paráfrasis del esquema en vez de un
  `SELECT`, y el chat muestra "El modelo generó una consulta no permitida:
  Solo se permiten consultas SELECT"): es el síntoma típico de un modelo
  demasiado pequeño para seguir instrucciones estructuradas — a `ai/smollm2`
  (~360M parámetros) y en menor medida a `ai/llama3.2:1B-Q8_0` les puede
  pasar en preguntas complejas. El validador que rechaza cualquier cosa que
  no sea un `SELECT` (`assistant/db_tools.py::_validate_select`) es
  intencional y **no debe quitarse**: si se quita, en vez de un error
  controlado obtendrías un error de sintaxis de Postgres al ejecutar texto
  que no es SQL, y además se pierde la protección contra que el modelo
  alucine una sentencia destructiva. La solución real es usar un modelo algo
  más grande o con mejor seguimiento de instrucciones — por eso el default
  del lab es `ai/deepseek-r1-distill-llama:8B-Q4_K_M`. Si igual falla con
  preguntas complejas, es esperable (ver "Nivel 4" arriba) y el chat siempre
  te muestra el SQL generado (botón "Ver SQL generado y filas") para
  depurarlo.

- **El chat tarda mucho más en responder que antes / se queda "pensando"**:
  es esperable con el modelo de razonamiento por defecto
  (`ai/deepseek-r1-distill-llama:8B-Q4_K_M`). Antes de dar la respuesta final
  genera un bloque interno `<think>...</think>` con su cadena de
  razonamiento, que `assistant/llm_client.py::_extract_sql` descarta
  automáticamente antes de validar el SQL — pero ese razonamiento sí consume
  tiempo de generación. En CPU (sin GPU) puede tardar bastante más que
  `ai/llama3.2:1B-Q8_0`. Si prefieres respuestas más rápidas a costa de menor
  fiabilidad en preguntas complejas, cambia `LLM_MODEL` en `.env` de vuelta a
  `ai/llama3.2:1B-Q8_0`.

- **Quiero reiniciar todo desde cero**:
  ```bash
  docker compose down -v   # borra también el volumen de Postgres
  docker compose up --build
  ```

## Estructura del repositorio

```
.
├── docker-compose.yml
├── .env.example
└── django_app/
    ├── Dockerfile
    ├── entrypoint.sh
    ├── manage.py
    ├── config/            # settings, urls, wsgi/asgi
    ├── shop/              # modelos del dominio + seed_data
    └── assistant/         # db_tools, llm_client, mcp_server, chat web
```

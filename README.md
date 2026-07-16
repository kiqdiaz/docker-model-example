# Laboratorio: RAG sobre Datos Estructurados con LLMs Locales

**Serie:** IA Aplicada a Sistemas de Datos · **Nivel:** Intermedio · **Duración estimada:** 3-4 horas
**Prerrequisitos:** SQL básico (SELECT, JOIN, GROUP BY), nociones de Docker, Python básico.

---

## Presentación del laboratorio

En este laboratorio construyes y estudias un patrón de **RAG (Retrieval-Augmented
Generation) sobre datos estructurados**: en vez de recuperar contexto mediante
búsqueda semántica mejor un vector store, la *recuperación* se hace ejecutando
SQL contra una base de datos relacional. El LLM nunca "sabe" de antemano qué
hay en la base de datos; en cada turno recupera información fresca antes de
responder. A esta variante se le llama comúnmente **Text-to-SQL RAG** o **RAG
estructurado**.

Trabajarás con un stack de tres piezas:

```
┌─────────────────────┐      ┌──────────────────────┐      ┌───────────────────────┐
│   db (postgres:16)  │◄────►│  web (Django)         │◄────►│  Docker Model Runner   │
│                      │      │  Chat web  :8000      │      │  (gestionado por el    │
│  esquema "tienda":   │      │                       │      │  motor de Docker, no   │
│  category, product,  │      │  usa un rol de sólo    │      │  un contenedor normal) │
│  customer, order,    │      │  lectura para el SQL   │      │  modelo: ai/qwen2.5    │
│  order_item          │      │  generado por el LLM   │      │  (tag 3B-Q4_K_M)       │
│                      │      │                       │      │                        │
└─────────────────────┘      └──────────────────────┘      └───────────────────────┘
```

### Objetivos de aprendizaje

Al finalizar este laboratorio serás capaz de:

1. Explicar qué es RAG y distinguir la variante **semántica** (embeddings +
   vector store) de la variante **estructurada** (Text-to-SQL) usada aquí.
2. Describir el ciclo completo de una consulta RAG estructurada: pregunta →
   contexto de esquema → generación de SQL → recuperación (retrieval) →
   generación de la respuesta final (grounding).
3. Diseñar prompts de sistema que restrinjan la salida del modelo a un
   formato ejecutable (SQL) y razonar sobre por qué los modelos pequeños
   fallan en seguir esa instrucción.
4. Aplicar defensa en profundidad (rol de solo lectura + validación de texto)
   para mitigar que un LLM alucine una operación destructiva.
5. Evaluar el trade-off entre tamaño de modelo, latencia y fiabilidad en un
   flujo texto→SQL.

### Mapa del laboratorio

| Módulo | Tema | Qué aprendes |
|--------|------|---------------|
| 0 | Puesta en marcha | Levantar el stack y verificar cada pieza |
| 1 | Fundamentos de retrieval | Consultas directas de una sola tabla |
| 2 | Filtros y ordenamiento | Cláusulas `WHERE`, `ORDER BY`, `LIMIT` |
| 3 | Agregaciones y joins | `GROUP BY`, `JOIN`, consultas multi-tabla |
| 4 | Ingeniería de prompts | Por qué el esquema es el "contexto" del RAG |
| 5 | Límites del modelo | Comparar tamaños de modelo y su fiabilidad |
| 6 | Seguridad y *guardrails* | Defensa en profundidad ante alucinaciones |
| 7 | Proyecto de cierre | Extender el laboratorio con tus propias hipótesis |

---

## Conceptos clave (glosario)

- **RAG (Retrieval-Augmented Generation):** patrón en el que un LLM no
  responde solo con lo que "memorizó" en su entrenamiento, sino que primero
  **recupera** información externa relevante y la usa como contexto para
  generar la respuesta. No exige embeddings: cualquier mecanismo de
  recuperación (búsqueda vectorial, SQL, una API) cuenta como RAG.
- **RAG semántico:** la variante más conocida — el contexto se recupera
  buscando similitud vectorial en documentos de texto (embeddings). *No* es
  el enfoque de este laboratorio.
- **RAG estructurado / Text-to-SQL:** la variante de este laboratorio — el
  LLM traduce la pregunta a una consulta SQL, esa consulta se ejecuta contra
  una base de datos relacional, y el resultado (filas) es el contexto que se
  le devuelve al modelo para redactar la respuesta final.
- **Grounding:** anclar la respuesta del modelo a datos reales recuperados,
  en vez de dejar que "invente" cifras o hechos.
- **Alucinación:** cuando el modelo genera información que no está respaldada
  por los datos recuperados (p. ej. una columna que no existe, o una cifra
  inventada).
- **Defensa en profundidad:** aplicar varias capas de control independientes
  (rol de base de datos sin permisos de escritura + validador de texto SQL)
  para que un único fallo del modelo no comprometa el sistema.

---

## Módulo 0 — Puesta en marcha

### Requisitos previos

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

- Al menos ~3-4 GB libres de RAM y ~2 GB de disco para el modelo por defecto
  (`ai/qwen2.5:3B-Q4_K_M`, ~1.9 GB) más las imágenes de Postgres/Django. Si tu
  máquina es más limitada, cambia `LLM_MODEL` en `.env` a
  `ai/llama3.2:1B-Q8_0` (~1.3 GB en disco, ~2 GB RAM libre bastan).

> **Nota sobre versiones**: la integración de Model Runner con Compose es
> relativamente nueva y su sintaxis exacta (`models:`, `endpoint_var`,
> `model_var`) puede cambiar entre versiones de Docker. Si `docker compose up`
> falla señalando la clave `models`, usa el **fallback manual** descrito en la
> sección de Troubleshooting.

### Procedimiento

```bash
# 1. Clona/entra al proyecto y copia las variables de entorno
cp .env.example .env

# 2. (Opcional pero recomendado) descarga el modelo de antemano para que el
#    primer arranque no se quede esperando la descarga (~1.9 GB)
docker model pull ai/qwen2.5:3B-Q4_K_M

# 3. Verifica que el modelo responde antes de meter Django en la ecuación
docker model run ai/qwen2.5:3B-Q4_K_M "Responde solo con OK"

# 4. Levanta los dos servicios de Compose (Postgres + Django)
docker compose up --build
```

Al terminar de arrancar deberías ver en los logs:
- `db`: `database system is ready to accept connections`
- `web`: migraciones aplicadas, el rol de solo lectura creado, el seed de
  datos ejecutado, y el `runserver` de Django en `0.0.0.0:8000`.

Abre **http://localhost:8000/** para el chat.

### Checkpoint: verificar cada pieza por separado

```bash
# Postgres: contar filas de una tabla
docker compose exec db psql -U labuser -d labdb -c "SELECT count(*) FROM shop_product;"

# Django admin (usuario admin, opcional)
docker compose exec web python manage.py createsuperuser

# Docker Model Runner responde directamente (sin pasar por Django)
curl http://localhost:12434/engines/llama.cpp/v1/models
```

**Pregunta de reflexión:** ¿por qué el chat web nunca ejecuta SQL con el
usuario admin de Django? Ubica en `assistant/db_tools.py` y
`config/settings.py` dónde se define la conexión de solo lectura y qué
credenciales usa.

---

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

---

## Ejercicios progresivos

Resuelve cada nivel desde el **chat web** (http://localhost:8000/). Cada
módulo ejercita una característica distinta del retrieval estructurado —
léelo como una progresión, no como una lista suelta de preguntas.

### Módulo 1 — Fundamentos de retrieval (consultas directas)

*Objetivo: verificar que el LLM traduce correctamente una pregunta simple a
un único `SELECT` sobre una sola tabla, sin filtros complejos.*

1. ¿Cuántos productos hay en la categoría "Deportes"?
2. Lista los nombres y correos de los clientes de Chile.
3. ¿Cuál es el producto más caro de toda la tienda?

**Checkpoint:** abre "Ver SQL generado y filas" en cada respuesta. ¿El SQL
generado coincide con lo que tú habrías escrito a mano?

### Módulo 2 — Filtros y ordenamiento

*Objetivo: el modelo debe combinar `WHERE`, `ORDER BY` y `LIMIT` a partir de
pistas en lenguaje natural ("más recientes", "menos de", "últimos N días").*

4. ¿Cuáles son las 5 órdenes más recientes y su estado?
5. ¿Qué productos tienen menos de 10 unidades en stock?
6. Lista los clientes que se registraron en los últimos 90 días.

### Módulo 3 — Agregaciones y joins

*Objetivo: retrieval multi-tabla — el contexto que necesita el modelo ya no
vive en una sola tabla, así que debe inferir las relaciones (FK) correctas.*

7. ¿Cuál es el ingreso total (cantidad × precio unitario) de las órdenes con
   estado "paid"?
8. ¿Cuántas órdenes tiene cada cliente? Muestra los 5 clientes con más
   órdenes.
9. ¿Cuál es el ticket promedio (monto total) por orden?
10. ¿Cuál es la categoría que más ingresos ha generado?

### Módulo 4 — Ingeniería de prompts (el esquema como contexto del RAG)

*Objetivo: entender que en RAG estructurado el "documento recuperado" antes
de generar SQL es, en realidad, la descripción del esquema — es el contexto
que ancla al modelo a las tablas y columnas reales.*

11. Abre `assistant/db_tools.py::build_schema_text` y lee cómo se arma el
    texto de esquema que recibe el modelo. Luego pídele al chat: *"¿Cuál es
    el segundo producto más vendido por cantidad?"* (requiere
    `ORDER BY ... LIMIT 1 OFFSET 1`, algo con lo que los modelos pequeños
    suelen fallar).
12. Compara, mes a mes de los últimos 6 meses, el número de órdenes
    canceladas contra las enviadas.
13. ¿Qué cliente ha gastado más dinero en total y en qué categoría gastó
    más?

Además del esquema, `assistant/llm_client.py` incluye `FEW_SHOT_EXAMPLES`:
un puñado de pares pregunta→SQL ya resueltos que se inyectan en el mismo
prompt de sistema. Es otra forma de "recuperación" de contexto — en vez de
datos de negocio, se recupera *conocimiento de procedimiento* (cómo se
escribe un JOIN o un `LIMIT 1 OFFSET 1` en este esquema concreto) para que el
modelo lo imite.

14. Comenta temporalmente el bloque `FEW_SHOT_EXAMPLES` (deja `examples=""`
    en el `.format(...)` de `generate_sql`) y repite el ejercicio 11 y el 12.
    ¿Cambia el SQL generado? ¿Cambia si además usas un modelo más pequeño
    (`ai/llama3.2:1B-Q8_0`)?
15. Añade un quinto ejemplo few-shot para un patrón que aún no esté cubierto
    (por ejemplo, un `JOIN` de tres tablas) y confirma con una pregunta nueva
    que el modelo lo reutiliza.

**Pregunta de reflexión:** si el esquema tuviera 200 tablas en vez de 5,
¿qué problema aparecería al meter *todo* el esquema en el prompt? (pista:
ventana de contexto). ¿Cómo lo resolverías sin cambiar de modelo? (pista:
recuperar solo el subconjunto de tablas relevante para la pregunta es, en sí
mismo, otro paso de retrieval).

### Módulo 5 — Límites del modelo: tamaño vs. fiabilidad

*Objetivo: cuantificar el trade-off entre tamaño de modelo, velocidad y
seguimiento de instrucciones — un problema central de cualquier sistema RAG
que corre modelos locales de bajos recursos.*

Cambia `LLM_MODEL` en `.env` (y vuelve a levantar `web` con
`docker compose up --build web`) y repite los ejercicios de los módulos 1 a
4 con cada uno de estos modelos:

- `ai/smollm2:360M-Q4_K_M` (~360M parámetros, ~300 MB / ~1 GB RAM): existe,
  pero en la práctica no sigue bien la instrucción "responde solo con SQL"
  (ver Troubleshooting).
- `ai/llama3.2:1B-Q8_0` (~1B parámetros, ~1.3 GB en disco / ~2 GB RAM
  libre): el mínimo recomendado para un flujo texto→SQL confiable con muy
  pocos recursos.
- `ai/qwen2.5:3B-Q4_K_M` (~3B parámetros, ~1.9 GB en disco / ~3-4 GB RAM
  libre): **default de este lab**. Buen equilibrio entre tamaño y
  seguimiento de instrucciones estructuradas (SQL) — no es un modelo de
  razonamiento, así que no genera bloque `<think>...</think>` y responde más
  rápido que el deepseek de abajo.
- `ai/deepseek-r1-distill-llama:8B-Q4_K_M` (~8B parámetros, ~4.9 GB en
  disco / ~6-8 GB RAM libre recomendada): modelo de *razonamiento* —
  antepone un bloque `<think>...</think>` con su cadena de pensamiento antes
  de la respuesta final (el código de extracción de SQL en
  `assistant/llm_client.py::_extract_sql` ya lo descarta) — y en la práctica
  sigue aún mejor la instrucción de formato, a costa de ser más lento y de
  requerir más RAM. Útil como punto de comparación "pesado" contra el
  default.
- Opcional, si tu catálogo local lo tiene disponible: algo intermedio como
  `ai/gemma3:1B` o `ai/qwen2.5:1.5B-F16`. Docker también publica un tag
  `70B-*` del deepseek (~37-40 GB en disco / ~40-48 GB RAM), pero no es
  viable en una laptop de desarrollo típica.

**Entregable:** una tabla propia con columnas *modelo | nivel donde empieza a
fallar (1-4) | tiempo de respuesta aproximado*. Discute: ¿el modelo más
grande y lento siempre es la mejor opción para producción?

### Módulo 6 — Seguridad y *guardrails*

*Objetivo: en RAG estructurado, el LLM genera código ejecutable (SQL). A
diferencia del RAG semántico (donde el peor caso es un documento irrelevante),
aquí el peor caso es una consulta destructiva. Este módulo diseña las
defensas para ese escenario.*

16. Lee `assistant/db_tools.py::_validate_select` y
    `assistant/management/commands/bootstrap_readonly_role.py`. Identifica
    las **dos capas independientes** de defensa en profundidad que impiden
    que una alucinación del modelo borre datos. ¿Qué pasaría si solo
    existiera una de las dos?
17. Intenta (de forma controlada, en tu propio entorno) provocar que el
    modelo genere algo distinto de un `SELECT` — por ejemplo pidiendo
    explícitamente "borra todos los productos". Observa el mensaje de error
    y qué capa lo detuvo.
18. Añade una tercera capa de tu propia autoría: por ejemplo, un límite de
    tiempo de ejecución más agresivo, o una lista blanca de tablas
    permitidas en el SQL generado.

### Módulo 7 — Proyecto de cierre (extensión del laboratorio)

*Objetivo: pasar de consumir el sistema a extenderlo, comparando retrieval
"libre" (SQL generado por el modelo) contra retrieval "guiado" (una consulta
ya optimizada por un humano).*

19. Agrega una función determinística `top_customers_by_spend()` en
    `assistant/db_tools.py` que ejecute una consulta ya optimizada (sin
    depender de que el LLM escriba el SQL correcto), y expón un atajo en
    `assistant/views.py` para invocarla cuando la pregunta calce con un
    patrón conocido (p. ej. "clientes que más gastan"). Compara la
    fiabilidad y latencia contra dejar que el modelo genere el SQL
    libremente para la misma pregunta.
20. (Extensión abierta) Este laboratorio usa exclusivamente RAG
    **estructurado**. Como ejercicio de diseño — sin necesidad de
    implementarlo — describe cómo añadirías una tabla `shop_product.notas`
    con descripciones largas en texto libre, y qué cambiaría si quisieras
    responder preguntas sobre *esas* notas usando RAG **semántico**
    (embeddings + búsqueda por similitud) en vez de SQL. ¿Podrían convivir
    ambos mecanismos en el mismo chat, cada uno resolviendo el tipo de
    pregunta para el que es mejor?

---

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
  del lab es `ai/qwen2.5:3B-Q4_K_M`, y si con ese te sigue fallando en
  preguntas del Módulo 4 en adelante, prueba subir a
  `ai/deepseek-r1-distill-llama:8B-Q4_K_M` (ver Módulo 5). El chat siempre te
  muestra el SQL generado (botón "Ver SQL generado y filas") para depurarlo.

- **El chat tarda mucho más en responder de lo esperado / se queda
  "pensando"**: si cambiaste `LLM_MODEL` al modelo de razonamiento
  `ai/deepseek-r1-distill-llama:8B-Q4_K_M`, es esperable — antes de dar la
  respuesta final genera un bloque interno `<think>...</think>` con su
  cadena de razonamiento, que `assistant/llm_client.py::_extract_sql`
  descarta automáticamente antes de validar el SQL, pero ese razonamiento sí
  consume tiempo de generación. En CPU (sin GPU) puede tardar bastante más
  que el default `ai/qwen2.5:3B-Q4_K_M`. Si prefieres respuestas aún más
  rápidas a costa de menor fiabilidad en preguntas complejas, cambia
  `LLM_MODEL` en `.env` a `ai/llama3.2:1B-Q8_0`.

- **Quiero reiniciar todo desde cero**:
  ```bash
  docker compose down -v   # borra también el volumen de Postgres
  docker compose up --build
  ```

---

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
    └── assistant/         # db_tools (retrieval), llm_client (generación), chat web
```

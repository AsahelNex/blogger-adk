# Blogger ADK

Blog writer multiagente construido con Google ADK.

## Arquitectura

El agente raíz `blogger` orquesta dos workflows de alto nivel:

1. `robust_blog_planner`
2. `write_validated_blog`

El planner genera un outline con título, introducción, 4–6 secciones y conclusión,
y lo guarda con `output_key="blog_outline"`.

El writer consume `{blog_outline}` y guarda el artículo con
`output_key="blog_post"`.

Planner y writer usan checkers que responden exclusivamente `okay` o `retry`
y están envueltos en una clase heredada de `LoopAgent` con máximo 3 intentos.

El resultado final incluye el artículo completo, 3 títulos alternativos y
2 ganchos para X/Twitter.

## Instalación y ejecución

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
adk run blogger
```

Para la interfaz y la traza:

```bash
adk web
```

Abrir `http://127.0.0.1:8000`.

La API key se guarda en `blogger/.env` como `GOOGLE_API_KEY`.
El archivo está excluido de Git.

## Estado y persistencia

Toda escritura manual se hace mediante `context.state` o
`tool_context.state`, nunca modificando directamente `session.state`.

Esto permite que ADK genere el `state_delta` del evento y que
`DatabaseSessionService` persista correctamente el estado y el historial.

La base SQLite versionada está en `data/blogger_sessions.db`.
`get_or_create_session` recupera una sesión por `app_name`, `user_id` y
`session_id`.

Runner persistente:

```bash
python run_persistent.py --user-id asahel --session-id blogger-main
```

Prueba de persistencia:

```bash
python scripts/verify_session_persistence.py write
python scripts/verify_session_persistence.py read
```

## Perfil y memoria

La tabla `user_profiles` almacena preferencias con `user_id`, clave y valor.
Las herramientas `recall_user_preferences` y `save_user_preference` siguen
el ciclo recordar → personalizar → presentar → aprender → guardar.

El proyecto configura `InMemoryMemoryService`, agrega `PreloadMemoryTool`
al root y guarda cada turno mediante `context.add_session_to_memory()`.

Para producción puede sustituirse por Vertex AI Memory Bank usando un modelo
para extracción de hechos y otro para embeddings.

## URLs y MCP

`URLVerifier` y `fetch_url` devuelven `verified`, `unverified` o
`inconclusive`. También bloquean localhost, IPs privadas y redirecciones
inseguras.

`server.py` expone `fetch_url` mediante MCP por stdio usando `FunctionTool`,
`adk_to_mcp_tool_type`, `list_tools`, `call_tool`, `TextContent`,
`stdio_server` y `asyncio.run`.

El root se conecta mediante `McpToolset` y `StdioConnectionParams`.

## Pruebas

```bash
python scripts/verify_outline_retry.py
python -m py_compile blogger/*.py scripts/*.py server.py run_persistent.py
```

La prueba de retry debe mostrar primero `retry` y luego `okay`.

## Evidencias

Guardar en `docs/evidence/adk-web-trace.png` una captura de `adk web`
mostrando la traza del root y los workflows de planificación y escritura.

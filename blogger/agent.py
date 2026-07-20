import sys
from pathlib import Path
from typing import AsyncGenerator

from google.adk.agents import BaseAgent, LlmAgent, LoopAgent, SequentialAgent
from google.adk.tools import FunctionTool
from google.adk.tools.agent_tool import AgentTool
from google.adk.tools.preload_memory_tool import preload_memory_tool
from google.adk.tools.mcp_tool import McpToolset, StdioConnectionParams
from mcp import StdioServerParameters

from .memory_service import save_session_to_memory
from .profile_tools import (
    recall_user_preferences,
    save_user_preference,
)
from .url_tools import fetch_url, verify_url
from google.adk.events import Event, EventActions


MODEL = "gemini-3.1-flash-lite"

PROJECT_ROOT = Path(__file__).resolve().parents[1]

mcp_url_toolset = McpToolset(
    connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(
            command=sys.executable,
            args=[str(PROJECT_ROOT / "server.py")],
            cwd=str(PROJECT_ROOT),
        ),
    ),
    tool_name_prefix="mcp",
)

url_verifier_tool = FunctionTool(verify_url)
fetch_url_tool = FunctionTool(fetch_url)
recall_preferences_tool = FunctionTool(recall_user_preferences)
save_preference_tool = FunctionTool(save_user_preference)


# ---------------------------------------------------------------------------
# PLANIFICACIÓN
# ---------------------------------------------------------------------------

blog_planner = LlmAgent(
    name="blog_planner",
    model=MODEL,
    description="Genera un esquema estructurado para un artículo técnico.",
    instruction="""
Eres un planificador de artículos técnicos dirigidos a ingenieros de software.

Preferencias persistentes recuperadas para este usuario:

{recalled_preferences}

Aplica únicamente las preferencias que sean relevantes al artículo actual,
por ejemplo tono, extensión, formato, idioma o cantidad de ejemplos.
Las preferencias nunca sustituyen los requisitos estructurales obligatorios.

A partir del tema solicitado por el usuario, crea un outline que contenga:

1. Un título principal.
2. Una introducción breve.
3. Entre 4 y 6 secciones principales.
4. Al menos 2 viñetas concretas dentro de cada sección.
5. Una conclusión.

Reglas para fuentes proporcionadas por el usuario:

- Cuando el usuario incluya una URL, llama primero a URLVerifier.
- Solo llama a fetch_url cuando URLVerifier devuelva status verified.
- Nunca utilices contenido de una URL con status unverified o inconclusive.
- Si hay varias URLs, valida cada una por separado.
- No inventes información que no aparezca en el contenido consultado.

No escribas todavía el artículo completo.
Entrega únicamente el outline en Markdown.
""",
    tools=[
        url_verifier_tool,
        fetch_url_tool,
    ],
    output_key="blog_outline",
)


outline_checker = LlmAgent(
    name="outline_checker",
    model=MODEL,
    description="Valida que el outline cumpla todos los requisitos.",
    instruction="""
Revisa el siguiente outline:

{blog_outline}

Comprueba que incluya:

- un título;
- una introducción;
- entre 4 y 6 secciones;
- al menos 2 viñetas en cada sección;
- una conclusión.

Responde únicamente con una de estas dos palabras en minúsculas:

okay
retry

No agregues explicaciones, signos, Markdown ni texto adicional.
""",
    output_key="outline_validation",
)


class LocalLoopAgent(LoopAgent):
    """LoopAgent que consume la señal escalate sin propagarla al agente padre."""

    async def _run_async_impl(self, ctx) -> AsyncGenerator[Event, None]:
        if not self.sub_agents:
            return

        iterations = self.max_iterations or 1

        for _ in range(iterations):
            should_exit = False

            for sub_agent in self.sub_agents:
                async for event in sub_agent.run_async(ctx):
                    if event.actions.escalate:
                        should_exit = True
                        clean_actions = event.actions.model_copy(
                            update={"escalate": False}
                        )
                        event = event.model_copy(
                            update={"actions": clean_actions}
                        )

                    yield event

                    if ctx.should_pause_invocation(event):
                        return

                if should_exit:
                    break

            if should_exit:
                return


class ExitOutlineLoopAgent(BaseAgent):
    """Finaliza el loop cuando el outline checker responde okay."""

    async def _run_async_impl(self, ctx) -> AsyncGenerator[Event, None]:
        validation = str(
            ctx.session.state.get("outline_validation", "")
        ).strip().lower()

        yield Event(
            author=self.name,
            actions=EventActions(escalate=validation == "okay"),
        )


exit_outline_loop = ExitOutlineLoopAgent(
    name="exit_outline_loop",
    description="Detiene el loop cuando el outline es válido.",
)


planner_validation_loop = LocalLoopAgent(
    name="planner_validation_loop",
    description="Genera y valida un outline, con máximo tres intentos.",
    sub_agents=[
        blog_planner,
        outline_checker,
        exit_outline_loop,
    ],
    max_iterations=3,
)


profile_recaller = LlmAgent(
    name="profile_recaller",
    model=MODEL,
    description="Recupera las preferencias persistentes del usuario.",
    instruction="""
Llama exactamente una vez a la herramienta recall_user_preferences.

No inventes, modifiques ni guardes preferencias durante este paso.
Después de ejecutar la herramienta, responde únicamente:

profile_loaded
""",
    tools=[
        recall_preferences_tool,
    ],
    output_key="profile_recall_status",
)


robust_blog_planner = SequentialAgent(
    name="robust_blog_planner",
    description=(
        "Recupera preferencias, personaliza el outline y lo valida "
        "con máximo tres intentos."
    ),
    sub_agents=[
        profile_recaller,
        planner_validation_loop,
    ],
)


# ---------------------------------------------------------------------------
# ESCRITURA
# ---------------------------------------------------------------------------

blog_writer = LlmAgent(
    name="blog_writer",
    model=MODEL,
    description="Convierte el outline validado en un artículo técnico.",
    instruction="""
Eres un redactor técnico para una audiencia de ingenieros de software.

Preferencias persistentes recuperadas para este usuario:

{recalled_preferences}

Respeta las preferencias relevantes de tono, extensión, formato, idioma,
uso de emojis y nivel de detalle, sin incumplir los requisitos del artículo.

Usa obligatoriamente este outline validado:

{blog_outline}

Escribe el artículo completo en Markdown.

Requisitos:

- Conserva el tema y la estructura principal del outline.
- Incluye una introducción clara.
- Desarrolla todas las secciones del outline.
- Incluye ideas prácticas y ejemplos concretos.
- Usa fragmentos de código cortos cuando aporten valor.
- Finaliza con una conclusión.
- No agregues títulos alternativos ni ganchos todavía.
""",
    output_key="blog_post",
)


post_checker = LlmAgent(
    name="post_checker",
    model=MODEL,
    description="Valida la estructura y claridad del artículo terminado.",
    instruction="""
Revisa el siguiente artículo:

{blog_post}

Comprueba que:

- tenga un título;
- tenga una introducción;
- desarrolle todas las secciones del outline;
- incluya contenido práctico para ingenieros;
- tenga una conclusión;
- esté escrito en Markdown claro.

Responde únicamente con una de estas dos palabras en minúsculas:

okay
retry

No agregues explicaciones, signos, Markdown ni texto adicional.
""",
    output_key="post_validation",
)


class ExitPostLoopAgent(BaseAgent):
    """Finaliza el loop cuando el post checker responde okay."""

    async def _run_async_impl(self, ctx) -> AsyncGenerator[Event, None]:
        validation = str(
            ctx.session.state.get("post_validation", "")
        ).strip().lower()

        yield Event(
            author=self.name,
            actions=EventActions(escalate=validation == "okay"),
        )


exit_post_loop = ExitPostLoopAgent(
    name="exit_post_loop",
    description="Detiene el loop cuando el artículo es válido.",
)


robust_blog_writer = LocalLoopAgent(
    name="robust_blog_writer",
    description="Escribe y valida el artículo, con máximo tres intentos.",
    sub_agents=[
        blog_writer,
        post_checker,
        exit_post_loop,
    ],
    max_iterations=3,
)


# ---------------------------------------------------------------------------
# SALIDA DEL WORKFLOW DE ESCRITURA
# ---------------------------------------------------------------------------

blog_post_presenter = LlmAgent(
    name="blog_post_presenter",
    model=MODEL,
    description="Devuelve el artículo validado al agente orquestador.",
    instruction="""
Devuelve exactamente el siguiente artículo validado, sin resumirlo,
reescribirlo ni agregar comentarios:

{blog_post}
""",
    include_contents="none",
)


preference_learner = LlmAgent(
    name="preference_learner",
    model=MODEL,
    description=(
        "Aprende preferencias explícitas y duraderas de la solicitud actual."
    ),
    instruction="""
El artículo ya fue escrito, validado y presentado dentro del workflow.

Ahora analiza la solicitud original del usuario y aprende únicamente
preferencias explícitas y reutilizables para artículos futuros.

Ejemplos válidos:

- tono formal, casual, técnico o sencillo;
- artículos breves, medianos o extensos;
- idioma preferido;
- usar o evitar emojis;
- incluir muchos o pocos ejemplos de código;
- formato o audiencia habitual.

No guardes:

- el tema específico del artículo;
- URLs;
- datos temporales;
- conclusiones inferidas que el usuario no expresó;
- preferencias que ya existan con el mismo valor.

Por cada preferencia explícita nueva o modificada, llama a
save_user_preference usando una clave breve y estable.

Después responde únicamente con una de estas opciones:

preferences_saved
no_preferences
""",
    tools=[
        save_preference_tool,
    ],
    output_key="preference_learning_status",
)


final_blog_post_presenter = LlmAgent(
    name="final_blog_post_presenter",
    model=MODEL,
    description=(
        "Devuelve el artículo y las preferencias que debe aplicar el root."
    ),
    instruction="""
Devuelve exactamente el siguiente formato:

PREFERENCIAS_INTERNAS:
{recalled_preferences}

ARTICULO_VALIDADO:
{blog_post}

No resumas ni reescribas el artículo.
Las preferencias son metadatos internos para el agente orquestador.
""",
    include_contents="none",
)


write_validated_blog = SequentialAgent(
    name="write_validated_blog",
    description=(
        "Escribe, valida y presenta el artículo; después aprende y guarda "
        "preferencias explícitas del usuario."
    ),
    sub_agents=[
        robust_blog_writer,
        blog_post_presenter,
        preference_learner,
        final_blog_post_presenter,
    ],
)


# ---------------------------------------------------------------------------
# ORQUESTADOR RAÍZ
# ---------------------------------------------------------------------------

plan_blog_tool = AgentTool(
    agent=robust_blog_planner,
)

write_blog_tool = AgentTool(
    agent=write_validated_blog,
)


root_agent = LlmAgent(
    name="blogger",
    model=MODEL,
    description="Orquesta la planificación y escritura de artículos técnicos.",
    instruction="""
Eres el orquestador de un sistema multi-agente para crear artículos técnicos.

Sigue obligatoriamente estos pasos y en este orden:

1. Llama a robust_blog_planner. Incluye en la solicitud el tema y todas
   las preferencias explícitas del usuario. Este workflow recordará el perfil,
   personalizará el outline y lo validará.
2. Llama a write_validated_blog. Incluye nuevamente el tema y todas las
   preferencias explícitas. Este workflow escribirá, validará, presentará,
   aprenderá y guardará preferencias reutilizables.
3. La respuesta de write_validated_blog contiene:
   - PREFERENCIAS_INTERNAS;
   - ARTICULO_VALIDADO.

   No muestres la sección PREFERENCIAS_INTERNAS al usuario.
   Aplica todas esas preferencias tanto al artículo como a los elementos
   adicionales.

   Tu respuesta final debe seguir obligatoriamente este orden:

   1. Copia completo y sin modificaciones todo el contenido que aparece
      después de ARTICULO_VALIDADO.
   2. Después del artículo, agrega el encabezado "### Títulos alternativos"
      y exactamente 3 títulos alternativos.
   3. Después agrega el encabezado "### Ganchos para X/Twitter"
      y exactamente 2 ganchos breves.

   Nunca omitas, resumas, reemplaces ni describas el ARTICULO_VALIDADO.
   No respondas únicamente con títulos y ganchos.
   La respuesta se considera incompleta si no contiene primero el artículo
   completo recibido desde write_validated_blog.

   Si la preferencia uso_emojis indica evitar, no incluyas ningún emoji
   en títulos, encabezados, artículo ni ganchos.

Cuando la solicitud incluya una URL pública, puedes usar la herramienta
MCP fetch_url para obtener su contenido antes de delegar la planificación.
Nunca uses contenido cuyo resultado no sea verified.

No intentes planificar ni escribir el artículo por tu cuenta.
Delega la planificación y escritura únicamente a los dos workflows de alto nivel.
No llames directamente a los agentes internos ni a sus checkers.
""",
    tools=[
        preload_memory_tool,
        plan_blog_tool,
        write_blog_tool,
        mcp_url_toolset,
    ],
    after_agent_callback=save_session_to_memory,
    output_key="final_blog_package",
)

import asyncio
import sys
from pathlib import Path
from typing import AsyncGenerator

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
load_dotenv(PROJECT_ROOT / "blogger" / ".env")

from google.adk.agents import BaseAgent, LlmAgent
from google.adk.events import Event, EventActions
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from blogger.agent import (
    MODEL,
    ExitOutlineLoopAgent,
    LocalLoopAgent,
)


class RetryDemoPlanner(BaseAgent):
    """Genera primero un outline inválido y después uno válido."""

    async def _run_async_impl(self, ctx) -> AsyncGenerator[Event, None]:
        attempt = int(ctx.session.state.get("retry_demo_attempt", 0)) + 1

        if attempt == 1:
            outline = """
# Docker en Node.js

## Introducción
Presentación del tema.

## 1. Imagen base
- Elegir una versión específica.
- Comparar Alpine y Debian Slim.

## 2. Dependencias
- Utilizar npm ci.
- Aprovechar la caché de capas.

## 3. Seguridad
- Ejecutar como usuario no root.
- Evitar secretos dentro de la imagen.

## 4. Producción
- Manejar SIGTERM.
- Configurar health checks.
"""
        else:
            outline = """
# Docker en Node.js

## Introducción
Presentación del tema.

## 1. Imagen base
- Elegir una versión específica.
- Comparar Alpine y Debian Slim.

## 2. Dependencias
- Utilizar npm ci.
- Aprovechar la caché de capas.

## 3. Seguridad
- Ejecutar como usuario no root.
- Evitar secretos dentro de la imagen.

## 4. Producción
- Manejar SIGTERM.
- Configurar health checks.

## Conclusión
Resumen de las recomendaciones principales.
"""

        yield Event(
            author=self.name,
            content=types.Content(
                role="model",
                parts=[types.Part.from_text(text=outline.strip())],
            ),
            actions=EventActions(
                state_delta={
                    "blog_outline": outline.strip(),
                    "retry_demo_attempt": attempt,
                }
            ),
        )


checker = LlmAgent(
    name="retry_demo_outline_checker",
    model=MODEL,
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

exit_agent = ExitOutlineLoopAgent(
    name="retry_demo_exit",
    description="Finaliza la prueba cuando el outline es válido.",
)

retry_demo = LocalLoopAgent(
    name="retry_demo",
    description="Demuestra un retry real causado por una sección faltante.",
    sub_agents=[
        RetryDemoPlanner(name="retry_demo_planner"),
        checker,
        exit_agent,
    ],
    max_iterations=3,
)


async def main() -> None:
    session_service = InMemorySessionService()
    runner = Runner(
        app_name="retry_demo",
        agent=retry_demo,
        session_service=session_service,
    )

    session = await session_service.create_session(
        app_name="retry_demo",
        user_id="asahel",
    )

    message = types.Content(
        role="user",
        parts=[types.Part.from_text(text="Ejecuta la prueba de reintento.")],
    )

    async for event in runner.run_async(
        user_id="asahel",
        session_id=session.id,
        new_message=message,
    ):
        if event.author == "retry_demo_planner":
            attempt = event.actions.state_delta.get("retry_demo_attempt")
            print(f"planner intento {attempt}")

        if event.author == "retry_demo_outline_checker" and event.content:
            text = "".join(
                part.text or ""
                for part in event.content.parts
                if not part.thought
            ).strip()
            print(f"checker: {text}")

    await runner.close()


if __name__ == "__main__":
    asyncio.run(main())

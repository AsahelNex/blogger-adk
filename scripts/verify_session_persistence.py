"""Comprueba persistencia de estado e historial entre procesos."""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import AsyncGenerator

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from google.adk.agents import BaseAgent
from google.adk.events import Event, EventActions
from google.adk.runners import Runner
from google.genai import types

from blogger.session_service import (
    SESSION_DB_PATH,
    get_or_create_session,
    session_service,
)


APP_NAME = "blogger_persistence_test"
USER_ID = "asahel"
SESSION_ID = "persistent-session-001"


class PersistenceProbeAgent(BaseAgent):
    """Escribe estado e historial usando eventos de ADK."""

    async def _run_async_impl(self, ctx) -> AsyncGenerator[Event, None]:
        yield Event(
            author=self.name,
            content=types.Content(
                role="model",
                parts=[
                    types.Part.from_text(
                        text="La sesión persistente fue escrita correctamente."
                    )
                ],
            ),
            actions=EventActions(
                state_delta={
                    "restart_probe": "persisted",
                    "preferred_blog_style": "técnico y práctico",
                }
            ),
        )


async def write_session() -> None:
    session, created = await get_or_create_session(
        app_name=APP_NAME,
        user_id=USER_ID,
        session_id=SESSION_ID,
        initial_state={"test_origin": "first_process"},
    )

    runner = Runner(
        app_name=APP_NAME,
        agent=PersistenceProbeAgent(name="persistence_probe"),
        session_service=session_service,
    )

    message = types.Content(
        role="user",
        parts=[
            types.Part.from_text(
                text="Guarda evidencia para comprobar la persistencia."
            )
        ],
    )

    async for _ in runner.run_async(
        user_id=USER_ID,
        session_id=session.id,
        new_message=message,
    ):
        pass

    stored_session = await session_service.get_session(
        app_name=APP_NAME,
        user_id=USER_ID,
        session_id=SESSION_ID,
    )

    await runner.close()

    if stored_session is None:
        raise RuntimeError("La sesión no pudo recuperarse después de escribirla.")

    print(f"db: {SESSION_DB_PATH}")
    print(f"created: {created}")
    print(f"session_id: {stored_session.id}")
    print(f"restart_probe: {stored_session.state.get('restart_probe')}")
    print(
        "preferred_blog_style: "
        f"{stored_session.state.get('preferred_blog_style')}"
    )
    print(f"events: {len(stored_session.events)}")


async def read_session() -> None:
    session, created = await get_or_create_session(
        app_name=APP_NAME,
        user_id=USER_ID,
        session_id=SESSION_ID,
    )

    print(f"db: {SESSION_DB_PATH}")
    print(f"created: {created}")
    print(f"session_id: {session.id}")
    print(f"restart_probe: {session.state.get('restart_probe')}")
    print(
        "preferred_blog_style: "
        f"{session.state.get('preferred_blog_style')}"
    )
    print(f"events: {len(session.events)}")

    last_text = ""

    for event in reversed(session.events):
        if not event.content or not event.content.parts:
            continue

        last_text = "".join(
            part.text or ""
            for part in event.content.parts
            if not part.thought
        ).strip()

        if last_text:
            break

    print(f"last_event_text: {last_text}")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["write", "read"])
    args = parser.parse_args()

    if args.mode == "write":
        await write_session()
    else:
        await read_session()


if __name__ == "__main__":
    asyncio.run(main())

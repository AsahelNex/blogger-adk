"""Runner interactivo con SQLite persistente y memoria semántica."""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from dotenv import load_dotenv
from google.adk.runners import Runner
from google.genai import types


PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT))
load_dotenv(PROJECT_ROOT / "blogger" / ".env")

from blogger.agent import root_agent
from blogger.memory_service import memory_service
from blogger.session_service import get_or_create_session, session_service


APP_NAME = "blogger"


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--user-id", default="asahel")
    parser.add_argument("--session-id", default="blogger-main")
    args = parser.parse_args()

    session, created = await get_or_create_session(
        app_name=APP_NAME,
        user_id=args.user_id,
        session_id=args.session_id,
    )

    runner = Runner(
        app_name=APP_NAME,
        agent=root_agent,
        session_service=session_service,
        memory_service=memory_service,
    )

    print(f"Sesión: {session.id}")
    print(f"Nueva: {created}")
    print("Escribe exit para terminar.")

    try:
        while True:
            prompt = input("\n[user]: ").strip()

            if prompt.lower() in {"exit", "quit"}:
                break

            if not prompt:
                continue

            message = types.Content(
                role="user",
                parts=[types.Part.from_text(text=prompt)],
            )

            response_parts: list[str] = []

            async for event in runner.run_async(
                user_id=args.user_id,
                session_id=session.id,
                new_message=message,
            ):
                if event.author != root_agent.name:
                    continue

                if not event.content or not event.content.parts:
                    continue

                for part in event.content.parts:
                    if part.thought or not part.text:
                        continue

                    response_parts.append(part.text)

            if response_parts:
                print(f"\n[{root_agent.name}]: {response_parts[-1]}")

    finally:
        await runner.close()


if __name__ == "__main__":
    asyncio.run(main())

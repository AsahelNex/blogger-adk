"""Configuración de sesiones persistentes para Blogger ADK."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from google.adk.sessions import DatabaseSessionService, Session


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SESSION_DB_PATH = PROJECT_ROOT / "data" / "blogger_sessions.db"
SESSION_DB_URL = f"sqlite+aiosqlite:///{SESSION_DB_PATH}"

session_service = DatabaseSessionService(
    db_url=SESSION_DB_URL,
)


async def get_or_create_session(
    *,
    app_name: str,
    user_id: str,
    session_id: str,
    initial_state: dict[str, Any] | None = None,
) -> tuple[Session, bool]:
    """Recupera una sesión persistente o la crea cuando todavía no existe."""
    existing_session = await session_service.get_session(
        app_name=app_name,
        user_id=user_id,
        session_id=session_id,
    )

    if existing_session is not None:
        return existing_session, False

    created_session = await session_service.create_session(
        app_name=app_name,
        user_id=user_id,
        session_id=session_id,
        state=initial_state or {},
    )

    return created_session, True

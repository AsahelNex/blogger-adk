"""Perfil persistente de usuario y herramientas para administrarlo."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any

from google.adk.tools.tool_context import ToolContext

from .session_service import SESSION_DB_PATH


def initialize_profile_table() -> None:
    """Crea la tabla key/value de perfiles cuando todavía no existe."""
    SESSION_DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(SESSION_DB_PATH) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS user_profiles (
                user_id TEXT NOT NULL,
                profile_key TEXT NOT NULL,
                profile_value TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (user_id, profile_key)
            )
            """
        )
        connection.commit()


def recall_user_preferences(
    tool_context: ToolContext,
) -> dict[str, Any]:
    """Recupera las preferencias persistentes del usuario actual."""
    initialize_profile_table()

    with sqlite3.connect(SESSION_DB_PATH) as connection:
        rows = connection.execute(
            """
            SELECT profile_key, profile_value
            FROM user_profiles
            WHERE user_id = ?
            ORDER BY profile_key
            """,
            (tool_context.user_id,),
        ).fetchall()

    preferences = {
        profile_key: profile_value
        for profile_key, profile_value in rows
    }

    # Se escribe mediante context.state para que ADK registre el state_delta.
    tool_context.state["recalled_preferences"] = preferences

    return {
        "status": "found" if preferences else "empty",
        "user_id": tool_context.user_id,
        "preferences": preferences,
    }


def save_user_preference(
    key: str,
    value: str,
    tool_context: ToolContext,
) -> dict[str, Any]:
    """Guarda una preferencia key/value para el usuario actual."""
    normalized_key = key.strip().lower().replace(" ", "_")
    normalized_value = value.strip()

    if not normalized_key:
        return {
            "status": "error",
            "reason": "La clave de la preferencia no puede estar vacía.",
        }

    if not normalized_value:
        return {
            "status": "error",
            "reason": "El valor de la preferencia no puede estar vacío.",
        }

    if len(normalized_key) > 100:
        return {
            "status": "error",
            "reason": "La clave no puede superar 100 caracteres.",
        }

    if len(normalized_value) > 2_000:
        return {
            "status": "error",
            "reason": "El valor no puede superar 2000 caracteres.",
        }

    initialize_profile_table()

    updated_at = datetime.now(timezone.utc).isoformat()

    with sqlite3.connect(SESSION_DB_PATH) as connection:
        connection.execute(
            """
            INSERT INTO user_profiles (
                user_id,
                profile_key,
                profile_value,
                updated_at
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, profile_key)
            DO UPDATE SET
                profile_value = excluded.profile_value,
                updated_at = excluded.updated_at
            """,
            (
                tool_context.user_id,
                normalized_key,
                normalized_value,
                updated_at,
            ),
        )
        connection.commit()

    recalled_preferences = dict(
        tool_context.state.get("recalled_preferences", {})
    )
    recalled_preferences[normalized_key] = normalized_value

    # Estas escrituras generan el state_delta del evento de la herramienta.
    tool_context.state["recalled_preferences"] = recalled_preferences
    tool_context.state[f"user_preference:{normalized_key}"] = normalized_value

    return {
        "status": "saved",
        "user_id": tool_context.user_id,
        "key": normalized_key,
        "value": normalized_value,
        "updated_at": updated_at,
    }

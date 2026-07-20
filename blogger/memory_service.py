"""Memoria semántica para el blog writer."""

from google.adk.memory import InMemoryMemoryService


memory_service = InMemoryMemoryService()


async def save_session_to_memory(context) -> None:
    """Guarda los eventos del turno para recuperarlos semánticamente después."""
    await context.add_session_to_memory()

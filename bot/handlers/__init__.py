# Handlers module

from bot.handlers.chat import router as chat_router
from bot.handlers.private import router as private_router

__all__ = ["chat_router", "private_router"]

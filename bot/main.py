"""
Main entry point for Nokta Chat Bot.

This module initializes and runs the Telegram bot with all handlers,
middleware, and scheduled tasks.

Requirements: All
"""

import asyncio
import logging
from typing import Any, Awaitable, Callable, Dict

from aiogram import Bot, Dispatcher, BaseMiddleware
from aiogram.enums import ParseMode
from aiogram.client.default import DefaultBotProperties
from aiogram.types import TelegramObject

from bot.config import settings
from bot.models import init_db, async_session
from bot.handlers.chat import router as chat_router
from bot.handlers.private import router as private_router
from bot.tasks import setup_scheduler, start_scheduler, stop_scheduler

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


class DatabaseMiddleware(BaseMiddleware):
    """
    Middleware that provides database session to handlers.
    
    This middleware creates a new database session for each update
    and passes it to handlers via the 'session' key in data dict.
    The session is automatically closed after the handler completes.
    """
    
    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        async with async_session() as session:
            data["session"] = session
            return await handler(event, data)


async def on_startup(bot: Bot):
    """Actions to perform on bot startup."""
    logger.info("Initializing database...")
    await init_db()
    logger.info("Database initialized successfully")
    
    # Initialize default settings
    logger.info("Initializing bot settings...")
    from bot.services.settings import SettingsService
    async with async_session() as session:
        settings_service = SettingsService(session)
        await settings_service.init_default_settings()
    logger.info("Bot settings initialized")
    
    # Setup and start scheduler
    logger.info("Setting up scheduler...")
    setup_scheduler(bot)
    start_scheduler()
    logger.info("Scheduler started successfully")
    
    bot_info = await bot.get_me()
    logger.info(f"Bot started: @{bot_info.username}")


async def on_shutdown(bot: Bot):
    """Actions to perform on bot shutdown."""
    logger.info("Stopping scheduler...")
    stop_scheduler()
    logger.info("Bot shutting down...")


async def main():
    """Main entry point for the bot."""
    # Initialize bot with default properties
    bot = Bot(
        token=settings.BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML)
    )
    
    # Initialize dispatcher
    dp = Dispatcher()
    
    # Register startup and shutdown handlers
    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)
    
    # Register database middleware for all update types
    dp.update.middleware(DatabaseMiddleware())
    
    # Register routers
    # Chat router handles: moderation commands, captcha, games, messages in monitored chat
    dp.include_router(chat_router)
    
    # Private router handles: admin panel in private messages
    dp.include_router(private_router)
    
    logger.info("All routers registered successfully")
    logger.info("Starting bot polling...")
    
    try:
        # skip_updates=True - игнорировать старые сообщения при запуске
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types(), skip_updates=True)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())

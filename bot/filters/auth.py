"""Authorization filters for the bot."""

from aiogram.filters import Filter
from aiogram.types import Message, CallbackQuery
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from bot.config import settings
from bot.models.moderation import Moderator
from bot.models.base import async_session


class AdminFilter(Filter):
    """Filter that checks if user is an admin (in ADMIN_IDS from .env)."""
    
    async def __call__(self, event: Message | CallbackQuery) -> bool:
        user = event.from_user
        if user is None:
            return False
        return user.id in settings.admin_ids_list


class ModeratorFilter(Filter):
    """Filter that checks if user is a moderator or admin.
    
    Admins (from ADMIN_IDS) are always considered moderators.
    Additionally checks the moderators table in the database.
    """
    
    async def __call__(self, event: Message | CallbackQuery) -> bool:
        user = event.from_user
        if user is None:
            return False
        
        user_id = user.id
        
        # Admins are always moderators
        if user_id in settings.admin_ids_list:
            return True
        
        # Check moderators table
        async with async_session() as session:
            result = await session.execute(
                select(Moderator).where(Moderator.user_id == user_id)
            )
            moderator = result.scalar_one_or_none()
            return moderator is not None


class ChatFilter(Filter):
    """Filter that checks if message is from the configured chat (CHAT_ID from .env)."""
    
    async def __call__(self, event: Message | CallbackQuery) -> bool:
        import logging
        logger = logging.getLogger(__name__)
        
        if isinstance(event, Message):
            logger.info(f"ChatFilter: message from chat {event.chat.id}, expected {settings.CHAT_ID}")
            return event.chat.id == settings.CHAT_ID
        elif isinstance(event, CallbackQuery) and event.message:
            logger.info(f"ChatFilter: callback from chat {event.message.chat.id}, expected {settings.CHAT_ID}")
            return event.message.chat.id == settings.CHAT_ID
        return False

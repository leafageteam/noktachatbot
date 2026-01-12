"""Chat handlers for moderation commands in the monitored chat."""

import logging
import time
from datetime import timedelta
from typing import Dict, Tuple, Optional

from aiogram import Router, Bot, F
from aiogram.filters import Command, ChatMemberUpdatedFilter, KICKED, LEFT, RESTRICTED, MEMBER
from aiogram.types import Message, ChatPermissions, ChatMemberUpdated, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from sqlalchemy import select

from bot.config import settings
from bot.filters.auth import ChatFilter, ModeratorFilter
from bot.models.base import async_session
from bot.models.user import User
from bot.models.message import Message as MessageModel
from bot.services.moderation import ModerationService, parse_duration
from bot.services.captcha import CaptchaService
from bot.services.ai_analyzer import get_ai_analyzer
from bot.keyboards.inline import (
    captcha_keyboard, close_button, game_menu, bet_keyboard,
    rps_choice_keyboard, challenge_keyboard, chat_stats_menu,
    chat_top_menu, chat_top_period_menu, chat_stats_back, chat_top_back,
    conflict_menu, conflict_list_keyboard, conflict_back,
    me_menu, me_back, help_menu, help_back
)
from bot.services.game import GameService
from bot.services.stats import StatsService, PersonalStatsService
from bot.services.settings import (
    is_captcha_enabled, is_games_enabled, is_stats_enabled,
    is_giveaways_enabled, is_promocodes_enabled, is_ai_analysis_enabled, is_profanity_filter_enabled
)
from bot.models.conflict import Conflict

logger = logging.getLogger(__name__)

# Create router for chat handlers
router = Router(name="chat")

# Auto-delete delay for command messages (seconds)
COMMAND_MESSAGE_LIFETIME = 30  # 30 seconds

# Cooldown between commands (seconds)
COMMAND_COOLDOWN = 30  # 30 seconds

# Track user cooldowns: {user_id: last_command_timestamp}
_user_cooldowns: Dict[int, float] = {}

# Track user's last command message: {user_id: (chat_id, message_id)}
_user_last_messages: Dict[int, Tuple[int, int]] = {}

# Track message delete timestamps: {message_id: scheduled_delete_time}
_message_delete_times: Dict[int, float] = {}

# Max entries to keep in tracking dicts (prevent memory leak)
MAX_TRACKING_ENTRIES = 1000


def _cleanup_old_entries():
    """Clean up old entries from tracking dictionaries to prevent memory leaks."""
    global _user_cooldowns, _user_last_messages, _message_delete_times
    
    now = time.time()
    
    # Clean cooldowns older than 5 minutes
    if len(_user_cooldowns) > MAX_TRACKING_ENTRIES:
        expired = [uid for uid, ts in _user_cooldowns.items() if now - ts > 300]
        for uid in expired:
            _user_cooldowns.pop(uid, None)
    
    # Clean last messages if too many
    if len(_user_last_messages) > MAX_TRACKING_ENTRIES:
        # Keep only last 500
        items = list(_user_last_messages.items())[-500:]
        _user_last_messages.clear()
        _user_last_messages.update(items)
    
    # Clean message delete times if too many
    if len(_message_delete_times) > MAX_TRACKING_ENTRIES:
        # Remove expired entries
        expired = [mid for mid, ts in _message_delete_times.items() if ts < now]
        for mid in expired:
            _message_delete_times.pop(mid, None)


def _check_cooldown(user_id: int) -> Tuple[bool, int]:
    """
    Check if user is on cooldown.
    
    Args:
        user_id: Telegram user ID
        
    Returns:
        Tuple of (is_allowed, seconds_remaining)
    """
    # Periodically clean up old entries
    _cleanup_old_entries()
    
    # Admins bypass cooldown
    if user_id in settings.admin_ids_list:
        return (True, 0)
    
    now = time.time()
    last_time = _user_cooldowns.get(user_id, 0)
    elapsed = now - last_time
    
    if elapsed < COMMAND_COOLDOWN:
        return (False, int(COMMAND_COOLDOWN - elapsed))
    
    return (True, 0)


def _set_cooldown(user_id: int):
    """Set cooldown for user."""
    if user_id not in settings.admin_ids_list:
        _user_cooldowns[user_id] = time.time()


async def _delete_user_last_message(bot: Bot, user_id: int):
    """Delete user's previous command message if exists."""
    if user_id in _user_last_messages:
        chat_id, message_id = _user_last_messages[user_id]
        try:
            await bot.delete_message(chat_id, message_id)
        except Exception:
            pass
        del _user_last_messages[user_id]


def _track_user_message(user_id: int, chat_id: int, message_id: int):
    """Track user's command message for later deletion."""
    _user_last_messages[user_id] = (chat_id, message_id)


async def _auto_delete_message(message, delay_seconds: int):
    """Auto-delete a message after specified delay."""
    import asyncio
    import time
    
    message_id = message.message_id
    delete_time = time.time() + delay_seconds
    _message_delete_times[message_id] = delete_time
    
    try:
        await asyncio.sleep(delay_seconds)
        # Check if this is still the scheduled delete time (not rescheduled)
        current_scheduled = _message_delete_times.get(message_id, 0)
        if current_scheduled <= time.time():
            # Time to delete
            _message_delete_times.pop(message_id, None)
            await message.delete()
    except Exception:
        _message_delete_times.pop(message_id, None)


async def _send_ephemeral(message: Message, text: str, reply_markup=None, delete_command: bool = True, check_cooldown: bool = True):
    """
    Send a message in the group chat that auto-deletes after 30 seconds.
    
    Args:
        message: Original message to reply to
        text: Text to send
        reply_markup: Optional keyboard
        delete_command: Whether to delete the original command message
        check_cooldown: Whether to check and apply cooldown
        
    Returns:
        Sent message object or None
    """
    import asyncio
    
    user = message.from_user
    if not user:
        return None
    
    # Check cooldown
    if check_cooldown:
        allowed, remaining = _check_cooldown(user.id)
        if not allowed:
            # Delete command silently
            if delete_command:
                try:
                    await message.delete()
                except Exception:
                    pass
            return None
        
        # Set cooldown
        _set_cooldown(user.id)
        
        # Delete user's previous command message
        await _delete_user_last_message(message.bot, user.id)
    
    # Delete the command message
    if delete_command:
        try:
            await message.delete()
        except Exception:
            pass
    
    # Send message in the same chat (group)
    try:
        sent_msg = await message.answer(
            text=text,
            reply_markup=reply_markup
        )
        # Track message for deletion on next command
        _track_user_message(user.id, message.chat.id, sent_msg.message_id)
        # Schedule auto-delete after 30 seconds if no interaction
        asyncio.create_task(_auto_delete_message(sent_msg, COMMAND_MESSAGE_LIFETIME))
        return sent_msg
    except Exception as e:
        logger.error(f"Error sending ephemeral message: {e}")
        return None


async def _auto_delete_captcha(bot: Bot, chat_id: int, message_id: int, user_id: int, delay_seconds: int):
    """Auto-delete captcha message and kick user if not verified."""
    import asyncio
    try:
        await asyncio.sleep(delay_seconds)
        
        # Check if user still has pending captcha
        async with async_session() as session:
            captcha_service = CaptchaService(session)
            if await captcha_service.has_pending_captcha(user_id):
                # User didn't pass captcha - kick them
                try:
                    await bot.ban_chat_member(chat_id, user_id)
                    await bot.unban_chat_member(chat_id, user_id)  # Unban so they can rejoin
                except Exception:
                    pass
                
                # Remove captcha record
                await captcha_service.remove_captcha(user_id)
        
        # Delete captcha message
        try:
            await bot.delete_message(chat_id, message_id)
        except Exception:
            pass
            
    except Exception as e:
        logger.error(f"Error in auto-delete captcha: {e}")


def format_duration(duration: timedelta | None) -> str:
    """Format duration for display in messages."""
    if duration is None:
        return "навсегда"
    
    total_seconds = int(duration.total_seconds())
    
    if total_seconds >= 86400:  # days
        days = total_seconds // 86400
        return f"{days} дн." if days > 1 else "1 день"
    elif total_seconds >= 3600:  # hours
        hours = total_seconds // 3600
        return f"{hours} ч."
    else:  # minutes
        minutes = total_seconds // 60
        return f"{minutes} мин."


# ============== Help Command ==============

@router.message(Command("help"), ChatFilter())
async def help_command(message: Message):
    """
    Handle /help command - show available commands.
    """
    user = message.from_user
    if not user:
        return
    
    text = (
        f"📚 <b>Справка</b>\n\n"
        f"👤 {user.first_name}, вот доступные команды:\n\n"
        f"<b>🎮 Игры:</b>\n"
        f"/game — игровое меню\n"
        f"/duel — вызвать на дуэль\n"
        f"/promo КОД — активировать промокод\n\n"
        f"<b>📊 Статистика:</b>\n"
        f"/me — моя статистика\n"
        f"/stats — статистика чата\n"
        f"/top — топ пользователей\n\n"
        f"<b>ℹ️ Прочее:</b>\n"
        f"/help — эта справка"
    )
    
    await _send_ephemeral(message, text, reply_markup=help_menu(user.id))


# ============== Promocode Command ==============

@router.message(Command("promo"), ChatFilter())
async def promo_command(message: Message):
    """
    Handle /promo command - activate a promocode.
    
    Usage: /promo CODE
    """
    # Check if promocodes are enabled
    if not is_promocodes_enabled():
        try:
            await message.delete()
        except Exception:
            pass
        return
    
    user = message.from_user
    if not user:
        return
    
    # Parse promocode from command
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        await _send_ephemeral(
            message,
            "❌ Укажите промокод!\n\n"
            "Использование: /promo КОД",
            reply_markup=close_button(user.id)
        )
        return
    
    code = args[1].strip().upper()
    
    try:
        async with async_session() as session:
            game_service = GameService(session)
            
            success, msg = await game_service.use_promocode(
                user_id=user.id,
                code=code,
                first_name=user.first_name,
                username=user.username
            )
            
            if success:
                balance = await game_service.get_balance(user.id)
                await _send_ephemeral(
                    message,
                    f"✅ {msg}\n\n"
                    f"💰 Баланс: {balance} NC",
                    reply_markup=close_button(user.id)
                )
            else:
                await _send_ephemeral(
                    message,
                    f"❌ {msg}",
                    reply_markup=close_button(user.id)
                )
    except Exception as e:
        logger.error(f"Error using promocode: {e}")
        await _send_ephemeral(
            message,
            "❌ Ошибка при активации промокода",
            reply_markup=close_button(user.id)
        )


@router.callback_query(F.data.startswith("help:"))
async def help_callback(callback: CallbackQuery):
    """Handle help menu callbacks."""
    parts = callback.data.split(":")
    action = parts[1]
    
    # Verify user ownership
    if len(parts) >= 3:
        try:
            owner_id = int(parts[2])
            if callback.from_user.id != owner_id:
                await callback.answer("❌ Это не ваше меню!", show_alert=True)
                return
        except ValueError:
            pass
    
    _on_callback_interaction(callback)
    user_id = callback.from_user.id
    
    if action == "menu":
        text = (
            f"📚 <b>Справка</b>\n\n"
            f"Выберите категорию:"
        )
        await callback.message.edit_text(text, reply_markup=help_menu(user_id))
        
    elif action == "games":
        text = (
            f"🎮 <b>Игры</b>\n\n"
            f"<b>/game</b> — открыть игровое меню\n"
            f"• 🎰 Слоты — испытай удачу\n"
            f"• ✊ КНБ — камень-ножницы-бумага\n"
            f"• 🎲 Кости — кто выбросит больше\n"
            f"• 💰 Баланс — проверить NC\n"
            f"• 🎁 Ежедневный бонус — 10 NC в день\n\n"
            f"<b>/duel</b> — вызвать на дуэль\n"
            f"• /duel (ответ на сообщение)\n"
            f"• /duel @username\n"
            f"• /duel rps 50 @username"
        )
        await callback.message.edit_text(text, reply_markup=help_back(user_id))
        
    elif action == "stats":
        text = (
            f"📊 <b>Статистика</b>\n\n"
            f"<b>/me</b> — личная статистика\n"
            f"• Карма и уровень\n"
            f"• Количество сообщений\n"
            f"• Участие в конфликтах\n\n"
            f"<b>/stats</b> — статистика чата\n"
            f"• Сообщения за период\n"
            f"• Активность пользователей\n\n"
            f"<b>/top</b> — топ пользователей\n"
            f"• По сообщениям\n"
            f"• По мату 🤬\n"
            f"• По конфликтам ⚔️"
        )
        await callback.message.edit_text(text, reply_markup=help_back(user_id))
        
    elif action == "mod":
        text = (
            f"🛡 <b>Модерация</b>\n\n"
            f"<i>Команды для модераторов:</i>\n\n"
            f"<b>/ban</b> — забанить (ответ на сообщение)\n"
            f"• /ban 1d — на 1 день\n"
            f"• /ban 2h — на 2 часа\n\n"
            f"<b>/mute</b> — замутить\n"
            f"• /mute 30m — на 30 минут\n\n"
            f"<b>/warn</b> — предупреждение"
        )
        await callback.message.edit_text(text, reply_markup=help_back(user_id))
    
    await callback.answer()


# ============== Moderation Commands ==============

@router.message(Command("ban"), ChatFilter(), ModeratorFilter())
async def ban_command(message: Message, bot: Bot):
    """
    Handle /ban command in chat.
    
    Usage:
    - /ban (reply to message) - permanent ban
    - /ban Nd - ban for N days
    - /ban Nh - ban for N hours
    - /ban Nm - ban for N minutes
    
    Requirements: 2.1-2.4
    """
    # Must be a reply to a message
    if not message.reply_to_message:
        await message.reply("❌ Ответьте на сообщение пользователя, которого хотите забанить.", reply_markup=close_button())
        return
    
    target_user = message.reply_to_message.from_user
    if not target_user:
        await message.reply("❌ Не удалось определить пользователя.", reply_markup=close_button())
        return
    
    # Don't allow banning admins
    if target_user.id in settings.admin_ids_list:
        await message.reply("❌ Нельзя забанить администратора.", reply_markup=close_button())
        return
    
    # Parse duration from command arguments
    duration = None
    args = message.text.split(maxsplit=1)
    if len(args) > 1:
        duration = parse_duration(args[1])
    
    try:
        async with async_session() as session:
            moderation_service = ModerationService(session)
            
            # Save ban to database
            ban = await moderation_service.ban_user(
                user_id=target_user.id,
                banned_by=message.from_user.id,
                duration=duration
            )
            
            # Actually ban the user in Telegram
            await bot.ban_chat_member(
                chat_id=settings.CHAT_ID,
                user_id=target_user.id,
                until_date=ban.expires_at
            )
            
            # Format response message
            duration_text = format_duration(duration)
            user_mention = f"<a href='tg://user?id={target_user.id}'>{target_user.first_name}</a>"
            
            await message.reply(
                f"🚫 Пользователь {user_mention} забанен {duration_text}.",
                reply_markup=close_button()
            )
            
            logger.info(
                f"User {target_user.id} banned by {message.from_user.id} "
                f"for {duration_text}"
            )
            
    except Exception as e:
        logger.error(f"Error banning user: {e}")
        await message.reply("❌ Произошла ошибка при бане пользователя.", reply_markup=close_button())


@router.message(Command("mute"), ChatFilter(), ModeratorFilter())
async def mute_command(message: Message, bot: Bot):
    """
    Handle /mute command in chat.
    
    Usage:
    - /mute (reply to message) - mute for 60 minutes (default)
    - /mute Nd - mute for N days
    - /mute Nh - mute for N hours
    - /mute Nm - mute for N minutes
    
    Requirements: 3.1-3.4
    """
    # Must be a reply to a message
    if not message.reply_to_message:
        await message.reply("❌ Ответьте на сообщение пользователя, которого хотите замутить.", reply_markup=close_button())
        return
    
    target_user = message.reply_to_message.from_user
    if not target_user:
        await message.reply("❌ Не удалось определить пользователя.", reply_markup=close_button())
        return
    
    # Don't allow muting admins
    if target_user.id in settings.admin_ids_list:
        await message.reply("❌ Нельзя замутить администратора.", reply_markup=close_button())
        return
    
    # Parse duration from command arguments (default: 60 minutes)
    duration = timedelta(minutes=60)  # Default duration
    args = message.text.split(maxsplit=1)
    if len(args) > 1:
        parsed = parse_duration(args[1])
        if parsed:
            duration = parsed
    
    try:
        async with async_session() as session:
            moderation_service = ModerationService(session)
            
            # Save mute to database
            mute = await moderation_service.mute_user(
                user_id=target_user.id,
                muted_by=message.from_user.id,
                duration=duration
            )
            
            # Actually restrict the user in Telegram (remove send_messages permission)
            await bot.restrict_chat_member(
                chat_id=settings.CHAT_ID,
                user_id=target_user.id,
                permissions=ChatPermissions(
                    can_send_messages=False,
                    can_send_audios=False,
                    can_send_documents=False,
                    can_send_photos=False,
                    can_send_videos=False,
                    can_send_video_notes=False,
                    can_send_voice_notes=False,
                    can_send_polls=False,
                    can_send_other_messages=False,
                    can_add_web_page_previews=False
                ),
                until_date=mute.expires_at
            )
            
            # Format response message
            duration_text = format_duration(duration)
            user_mention = f"<a href='tg://user?id={target_user.id}'>{target_user.first_name}</a>"
            
            await message.reply(
                f"🔇 Пользователь {user_mention} замучен на {duration_text}.",
                reply_markup=close_button()
            )
            
            logger.info(
                f"User {target_user.id} muted by {message.from_user.id} "
                f"for {duration_text}"
            )
            
    except Exception as e:
        logger.error(f"Error muting user: {e}")
        await message.reply("❌ Произошла ошибка при муте пользователя.", reply_markup=close_button())



# ============== Captcha Handlers ==============

@router.chat_member(ChatMemberUpdatedFilter(member_status_changed=KICKED >> MEMBER))
@router.chat_member(ChatMemberUpdatedFilter(member_status_changed=LEFT >> MEMBER))
@router.chat_member(ChatMemberUpdatedFilter(member_status_changed=RESTRICTED >> MEMBER))
async def on_new_member(event: ChatMemberUpdated, bot: Bot):
    """
    Handle new members joining the chat.
    
    Shows captcha to new members and restricts them until they pass.
    
    Requirements: 14.1, 14.2, 14.3
    """
    # Check if captcha is enabled
    if not is_captcha_enabled():
        return
    
    # Only process events in the configured chat
    if event.chat.id != settings.CHAT_ID:
        return
    
    new_member = event.new_chat_member.user
    
    # Don't show captcha to bots
    if new_member.is_bot:
        return
    
    logger.info(f"New member joined: {new_member.id} ({new_member.first_name})")
    
    try:
        async with async_session() as session:
            captcha_service = CaptchaService(session)
            
            # Check if user should see captcha
            if not await captcha_service.should_show_captcha(new_member.id):
                logger.info(f"User {new_member.id} is already verified, skipping captcha")
                return
            
            # Restrict user from sending messages
            await bot.restrict_chat_member(
                chat_id=settings.CHAT_ID,
                user_id=new_member.id,
                permissions=ChatPermissions(
                    can_send_messages=False,
                    can_send_audios=False,
                    can_send_documents=False,
                    can_send_photos=False,
                    can_send_videos=False,
                    can_send_video_notes=False,
                    can_send_voice_notes=False,
                    can_send_polls=False,
                    can_send_other_messages=False,
                    can_add_web_page_previews=False
                )
            )
            
            # Send captcha message - mention user so only they get notification
            user_mention = f"<a href='tg://user?id={new_member.id}'>{new_member.first_name}</a>"
            
            # Create temporary message to get ID
            temp_msg = await bot.send_message(
                chat_id=settings.CHAT_ID,
                text=f"🔐 {user_mention}, пройди проверку..."
            )
            
            # Create captcha with message_id
            captcha_data = await captcha_service.create_captcha(
                user_id=new_member.id,
                message_id=temp_msg.message_id
            )
            
            # Edit message to add question and keyboard
            # Note: Only the mentioned user will see notification, others will see message in chat
            # but won't be able to interact (buttons are user-locked)
            await bot.edit_message_text(
                chat_id=settings.CHAT_ID,
                message_id=temp_msg.message_id,
                text=(
                    f"🔐 <b>Проверка</b>\n\n"
                    f"{user_mention}, реши пример:\n\n"
                    f"🔢 <b>{captcha_data.question}</b>\n\n"
                    f"<i>⏱ 5 минут • Только для {new_member.first_name}</i>"
                ),
                reply_markup=captcha_keyboard(captcha_data.options, new_member.id)
            )
            
            # Schedule auto-delete of captcha message after 5 minutes
            import asyncio
            asyncio.create_task(_auto_delete_captcha(bot, settings.CHAT_ID, temp_msg.message_id, new_member.id, 300))
            
            logger.info(f"Captcha sent to user {new_member.id}")
            
    except Exception as e:
        logger.error(f"Error handling new member: {e}")


@router.callback_query(F.data.startswith("captcha:"))
async def captcha_answer(callback: CallbackQuery, bot: Bot):
    """
    Handle captcha answer callback.
    
    Verifies the answer and either grants access or shows error.
    
    Requirements: 14.4, 14.5, 14.7
    """
    # Parse callback data: captcha:user_id:answer
    parts = callback.data.split(":")
    if len(parts) != 3:
        await callback.answer("❌ Ошибка данных")
        return
    
    try:
        target_user_id = int(parts[1])
        answer = int(parts[2])
    except ValueError:
        await callback.answer("❌ Ошибка данных")
        return
    
    # Only the target user can answer their captcha
    if callback.from_user.id != target_user_id:
        await callback.answer("❌ Это не твоя капча!", show_alert=True)
        return
    
    try:
        async with async_session() as session:
            captcha_service = CaptchaService(session)
            
            # Verify answer
            is_correct = await captcha_service.verify_answer(target_user_id, answer)
            
            if is_correct:
                # Remove restrictions
                await bot.restrict_chat_member(
                    chat_id=settings.CHAT_ID,
                    user_id=target_user_id,
                    permissions=ChatPermissions(
                        can_send_messages=True,
                        can_send_audios=True,
                        can_send_documents=True,
                        can_send_photos=True,
                        can_send_videos=True,
                        can_send_video_notes=True,
                        can_send_voice_notes=True,
                        can_send_polls=True,
                        can_send_other_messages=True,
                        can_add_web_page_previews=True
                    )
                )
                
                # Mark user as verified
                await captcha_service.mark_user_verified(
                    user_id=target_user_id,
                    username=callback.from_user.username,
                    first_name=callback.from_user.first_name
                )
                
                # Remove captcha and get message_id
                message_id = await captcha_service.remove_captcha(target_user_id)
                
                # Delete captcha message
                if message_id and callback.message:
                    try:
                        await bot.delete_message(
                            chat_id=settings.CHAT_ID,
                            message_id=message_id
                        )
                    except Exception:
                        pass  # Message might already be deleted
                
                await callback.answer("✅ Добро пожаловать!", show_alert=True)
                logger.info(f"User {target_user_id} passed captcha")
                
            else:
                # Wrong answer
                await callback.answer("❌ Неправильный ответ! Попробуй ещё раз.", show_alert=True)
                logger.info(f"User {target_user_id} failed captcha attempt")
                
    except Exception as e:
        logger.error(f"Error processing captcha answer: {e}")
        await callback.answer("❌ Произошла ошибка")


@router.message(ChatFilter(), ~(F.text & F.text.startswith('/')))
async def on_chat_message(message: Message, bot: Bot):
    """
    Handle all messages in the monitored chat.
    
    - Auto-verifies existing members on first message
    - Deletes messages from users with pending captcha
    - Analyzes messages with AI for profanity and conflicts
    - Updates user statistics and stores message metadata
    
    Requirements: 4.2, 4.3, 14.8, 14.9, 14.10
    """
    if not message.from_user:
        return
    
    user = message.from_user
    
    # Skip bots
    if user.is_bot:
        return
    
    try:
        async with async_session() as session:
            captcha_service = CaptchaService(session)
            
            # Check if user has pending captcha
            if await captcha_service.has_pending_captcha(user.id):
                # Delete message from restricted user
                try:
                    await message.delete()
                except Exception:
                    pass
                return
            
            # Auto-verify existing members on first message
            was_verified = await captcha_service.auto_verify_existing_member(
                user_id=user.id,
                username=user.username,
                first_name=user.first_name
            )
            
            if was_verified:
                logger.info(f"Auto-verified existing member: {user.id}")
            
            # Process message with AI analyzer (only for text messages)
            if message.text:
                await _process_message_with_ai(
                    session=session,
                    user_id=user.id,
                    username=user.username,
                    first_name=user.first_name,
                    text=message.text
                )
                
    except Exception as e:
        logger.error(f"Error processing chat message: {e}")


async def _process_message_with_ai(
    session,
    user_id: int,
    username: str | None,
    first_name: str,
    text: str
) -> None:
    """
    Process message with local profanity filter and queue for conflict analysis.
    
    - Uses LOCAL keyword filter for profanity (no API call)
    - Queues message for batch conflict analysis (every 30 min)
    - Updates user's profanity_count
    - Stores message metadata
    
    Requirements: 4.2, 4.3
    """
    try:
        # Get AI analyzer
        ai_analyzer = get_ai_analyzer()
        
        # Use LOCAL filter for profanity (no API call!)
        analysis = ai_analyzer.analyze_message_local(text)
        
        # Queue message for batch conflict analysis (processed every 30 min)
        ai_analyzer.queue_for_conflict_analysis(
            user_id=user_id,
            username=username,
            first_name=first_name,
            text=text
        )
        
        # Get or create user
        result = await session.execute(
            select(User).where(User.id == user_id)
        )
        db_user = result.scalar_one_or_none()
        
        if not db_user:
            db_user = User(
                id=user_id,
                username=username,
                first_name=first_name,
                is_verified=True
            )
            session.add(db_user)
        
        # Update user statistics based on local analysis
        if analysis.has_profanity:
            db_user.profanity_count += 1
            logger.info(f"Profanity detected from user {user_id}, severity: {analysis.severity}")
        
        # Store message with analysis results (conflict will be updated later)
        db_message = MessageModel(
            user_id=user_id,
            text=text[:4000],
            has_profanity=analysis.has_profanity,
            profanity_severity=analysis.severity,
            is_conflict=False  # Will be updated by batch analysis
        )
        session.add(db_message)
        
        await session.commit()
        
    except Exception as e:
        logger.error(f"Error processing message: {e}")
        await session.rollback()


@router.callback_query(F.data.startswith("close"))
async def close_message(callback: CallbackQuery):
    """
    Handle close button callback.
    
    Deletes the message. If user_id is specified in callback data,
    only that user can close the message.
    
    Requirements: 15.1, 15.2
    """
    try:
        # Check if user_id restriction exists
        parts = callback.data.split(":")
        if len(parts) >= 2:
            try:
                owner_id = int(parts[1])
                if callback.from_user.id != owner_id:
                    await callback.answer("❌ Вы не можете закрыть это сообщение!", show_alert=True)
                    return
            except ValueError:
                pass
        
        if callback.message:
            await callback.message.delete()
        await callback.answer()
    except Exception as e:
        logger.error(f"Error closing message: {e}")
        await callback.answer("❌ Не удалось удалить сообщение")


# ============== Giveaway Participation Handler ==============

@router.callback_query(F.data.startswith("giveaway:join:"))
async def giveaway_join_callback(callback: CallbackQuery):
    """
    Handle giveaway participation button.
    
    Registers user as a participant in the giveaway.
    """
    # Check if giveaways are enabled
    if not is_giveaways_enabled():
        await callback.answer("❌ Розыгрыши временно отключены", show_alert=True)
        return
    
    user = callback.from_user
    
    try:
        giveaway_id = int(callback.data.split(":")[2])
    except (ValueError, IndexError):
        await callback.answer("❌ Ошибка данных")
        return
    
    try:
        async with async_session() as session:
            from bot.services.giveaway import GiveawayService
            giveaway_service = GiveawayService(session)
            
            success, message = await giveaway_service.add_participant(
                giveaway_id=giveaway_id,
                user_id=user.id
            )
            
            if success:
                # Get updated participant count
                count = await giveaway_service.get_participant_count(giveaway_id)
                await callback.answer(f"✅ {message}\n\nУчастников: {count}", show_alert=True)
            else:
                await callback.answer(f"❌ {message}", show_alert=True)
                
    except Exception as e:
        logger.error(f"Error joining giveaway: {e}")
        await callback.answer("❌ Произошла ошибка при регистрации")


@router.callback_query(F.data == "giveaway:close_announce")
async def giveaway_close_announce_callback(callback: CallbackQuery):
    """
    Handle giveaway announcement close button.
    
    Only admins and moderators can close the announcement.
    """
    user = callback.from_user
    
    # Check if user is admin
    is_admin = user.id in settings.admin_ids_list
    
    # Check if user is moderator
    is_moderator = False
    if not is_admin:
        try:
            async with async_session() as session:
                from bot.models.moderation import Moderator
                result = await session.execute(
                    select(Moderator).where(Moderator.user_id == user.id)
                )
                is_moderator = result.scalar_one_or_none() is not None
        except Exception:
            pass
    
    if not is_admin and not is_moderator:
        await callback.answer("❌ Только админы и модераторы могут закрыть это сообщение!", show_alert=True)
        return
    
    try:
        await callback.message.delete()
        await callback.answer("✅ Сообщение удалено")
    except Exception as e:
        logger.error(f"Error closing giveaway announcement: {e}")
        await callback.answer("❌ Не удалось удалить сообщение")


# ============== Game Handlers ==============

# Store for pending RPS choices (challenge_id -> {user_id: choice})
# Limited to prevent memory leaks - old entries cleaned periodically
_rps_choices: dict[int, dict[int, str]] = {}

# Store for pending slot bets (user_id -> bet_amount)
_pending_slot_bets: dict[int, int] = {}


def _cleanup_game_storage():
    """Clean up old game storage entries."""
    global _rps_choices, _pending_slot_bets
    
    # Limit RPS choices to 100 entries
    if len(_rps_choices) > 100:
        # Keep only last 50
        items = list(_rps_choices.items())[-50:]
        _rps_choices.clear()
        _rps_choices.update(items)
    
    # Limit pending bets to 100 entries
    if len(_pending_slot_bets) > 100:
        _pending_slot_bets.clear()


@router.message(Command("game"), ChatFilter())
async def game_command(message: Message):
    """
    Handle /game command - show game menu.
    
    Sends response to user's DM for privacy.
    
    Requirements: 8.1, 8.2, 8.3
    """
    # Periodically clean up game storage
    _cleanup_game_storage()
    
    # Check if games are enabled
    if not is_games_enabled():
        try:
            await message.delete()
        except Exception:
            pass
        return
    
    user = message.from_user
    if not user:
        return
    
    await _send_ephemeral(
        message,
        f"🎮 <b>Игровое меню</b>\n\n"
        f"👤 {user.first_name}, выберите игру:",
        reply_markup=game_menu(user.id)
    )


@router.message(Command("duel"), ChatFilter())
async def duel_command(message: Message, bot: Bot):
    """
    Handle /duel command - challenge a specific user to a game.
    
    Usage:
    - /duel (reply to message) - challenge the user you replied to
    - /duel @username - challenge user by username
    - /duel rps 50 @username - challenge to RPS with 50 NC bet
    - /duel dice 100 - challenge to dice (reply to message)
    """
    # Check if games are enabled
    if not is_games_enabled():
        try:
            await message.delete()
        except Exception:
            pass
        return
    
    user = message.from_user
    if not user:
        return
    
    # Check cooldown
    allowed, remaining = _check_cooldown(user.id)
    if not allowed:
        try:
            await message.delete()
        except Exception:
            pass
        return
    
    # Set cooldown and delete previous message
    _set_cooldown(user.id)
    await _delete_user_last_message(bot, user.id)
    
    # Parse command arguments
    args = message.text.split()[1:]  # Remove /duel
    
    # Determine target user
    target_user = None
    target_user_id = None
    target_username = None
    
    # Check if reply to message
    if message.reply_to_message and message.reply_to_message.from_user:
        target_user = message.reply_to_message.from_user
        target_user_id = target_user.id
    
    # Check for @username in args
    for arg in args:
        if arg.startswith("@"):
            target_username = arg[1:]  # Remove @
            break
    
    # Parse game type and bet from args
    game_type = None
    bet = None
    
    for arg in args:
        if arg.lower() in ("rps", "кнб", "камень"):
            game_type = "rps"
        elif arg.lower() in ("dice", "кости"):
            game_type = "dice"
        elif arg.isdigit():
            bet = int(arg)
    
    # Delete command message
    try:
        await message.delete()
    except Exception:
        pass
    
    # If no target specified
    if not target_user_id and not target_username:
        import asyncio
        hint_msg = await message.answer(
            "❌ <b>Укажите соперника!</b>\n\n"
            "Способы:\n"
            "• Ответьте на сообщение соперника: /duel\n"
            "• Укажите юзернейм: /duel @username\n"
            "• С параметрами: /duel rps 50 @username\n\n"
            "Игры: rps (КНБ), dice (кости)\n"
            "Ставки: 10, 25, 50, 100 NC",
            reply_markup=close_button(user.id)
        )
        asyncio.create_task(_auto_delete_message(hint_msg, COMMAND_MESSAGE_LIFETIME))
        return
    
    # If username provided, try to find user
    if target_username and not target_user_id:
        # We'll store the username and resolve it when opponent accepts
        pass
    
    # Can't challenge yourself
    if target_user_id == user.id:
        import asyncio
        hint_msg = await message.answer(
            "❌ Нельзя вызвать себя на дуэль!",
            reply_markup=close_button(user.id)
        )
        asyncio.create_task(_auto_delete_message(hint_msg, COMMAND_MESSAGE_LIFETIME))
        return
    
    # If no game type specified, show selection
    if not game_type:
        if target_username:
            target_display = f"@{target_username}"
        elif target_user:
            target_display = f"@{target_user.username}" if target_user.username else target_user.first_name
        else:
            target_display = "соперника"
        target_data = target_username if target_username else str(target_user_id)
        
        await message.answer(
            f"⚔️ <b>Дуэль</b>\n\n"
            f"Вызов: {target_display}\n\n"
            f"Выберите игру:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="✊ КНБ", callback_data=f"duel:rps:{target_data}:{user.id}")],
                [InlineKeyboardButton(text="🎲 Кости", callback_data=f"duel:dice:{target_data}:{user.id}")],
                [InlineKeyboardButton(text="❌ Отмена", callback_data="close")]
            ])
        )
        return
    
    # If no bet specified, show bet selection
    if not bet:
        if target_username:
            target_display = f"@{target_username}"
        elif target_user:
            target_display = f"@{target_user.username}" if target_user.username else target_user.first_name
        else:
            target_display = "соперника"
        target_data = target_username if target_username else str(target_user_id)
        game_name = "КНБ" if game_type == "rps" else "Кости"
        
        await message.answer(
            f"⚔️ <b>Дуэль - {game_name}</b>\n\n"
            f"Вызов: {target_display}\n\n"
            f"Выберите ставку:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="10 NC", callback_data=f"duel:{game_type}:{target_data}:10:{user.id}")],
                [InlineKeyboardButton(text="25 NC", callback_data=f"duel:{game_type}:{target_data}:25:{user.id}")],
                [InlineKeyboardButton(text="50 NC", callback_data=f"duel:{game_type}:{target_data}:50:{user.id}")],
                [InlineKeyboardButton(text="100 NC", callback_data=f"duel:{game_type}:{target_data}:100:{user.id}")],
                [InlineKeyboardButton(text="❌ Отмена", callback_data="close")]
            ])
        )
        return
    
    # Create targeted challenge
    await _create_targeted_challenge(message, user, target_user, target_user_id, target_username, game_type, bet, bot)


async def _create_targeted_challenge(message: Message, challenger, target_user, target_user_id: int | None, target_username: str | None, game_type: str, bet: int, bot: Bot):
    """Create a challenge targeted at a specific user."""
    import asyncio
    
    try:
        async with async_session() as session:
            game_service = GameService(session)
            
            # Create challenge
            success, msg, challenge = await game_service.create_challenge(
                game_type=game_type,
                challenger_id=challenger.id,
                bet=bet,
                first_name=challenger.first_name,
                username=challenger.username
            )
            
            if not success:
                sent = await message.answer(msg, reply_markup=close_button())
                asyncio.create_task(_auto_delete_message(sent, COMMAND_MESSAGE_LIFETIME))
                return
            
            game_name = "КНБ" if game_type == "rps" else "Кости"
            game_emoji = "✊" if game_type == "rps" else "🎲"
            
            # Determine target display name
            if target_username:
                target_display = f"@{target_username}"
            elif target_user:
                target_display = f"@{target_user.username}" if target_user.username else target_user.first_name
            elif target_user_id:
                target_display = f"пользователя"
            else:
                target_display = "любого желающего"
            
            challenger_display = f"@{challenger.username}" if challenger.username else challenger.first_name
            
            sent = await message.answer(
                f"{game_emoji} <b>Вызов на дуэль!</b>\n\n"
                f"🎮 Игра: {game_name}\n"
                f"⚔️ {challenger_display} вызывает {target_display}\n"
                f"💰 Ставка: <b>{bet}</b> NC\n\n"
                f"Нажмите кнопку, чтобы принять вызов!\n\n"
                f"<i>Вызов истечёт через 3 мин.</i>",
                reply_markup=challenge_keyboard(game_type, challenge.id, bet, challenger.id)
            )
            
            # Auto-delete and cancel challenge after timeout
            asyncio.create_task(_auto_cancel_challenge(bot, sent, challenge.id, COMMAND_MESSAGE_LIFETIME))
            
    except Exception as e:
        logger.error(f"Error creating targeted challenge: {e}")
        sent = await message.answer("❌ Ошибка создания вызова", reply_markup=close_button())
        asyncio.create_task(_auto_delete_message(sent, 30))


async def _auto_cancel_challenge(bot: Bot, message, challenge_id: int, delay_seconds: int):
    """Auto-cancel challenge and delete message after timeout."""
    import asyncio
    try:
        await asyncio.sleep(delay_seconds)
        
        # Cancel challenge if still pending
        async with async_session() as session:
            game_service = GameService(session)
            challenge = await game_service.get_challenge(challenge_id)
            if challenge and challenge.status == "pending":
                await game_service.cancel_challenge(challenge_id)
        
        # Delete message
        try:
            await message.delete()
        except Exception:
            pass
            
    except Exception as e:
        logger.error(f"Error in auto-cancel challenge: {e}")


@router.callback_query(F.data.startswith("duel:"))
async def duel_callback(callback: CallbackQuery, bot: Bot):
    """Handle duel game/bet selection callbacks."""
    parts = callback.data.split(":")
    user = callback.from_user
    
    # Verify owner
    owner_id = int(parts[-1])
    if user.id != owner_id:
        await callback.answer("❌ Это не ваш вызов!", show_alert=True)
        return
    
    _on_callback_interaction(callback)
    
    if len(parts) == 4:
        # duel:game_type:target:owner_id - need to select bet
        game_type = parts[1]
        target_data = parts[2]
        
        game_name = "КНБ" if game_type == "rps" else "Кости"
        
        await callback.message.edit_text(
            f"⚔️ <b>Дуэль - {game_name}</b>\n\n"
            f"Выберите ставку:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="10 NC", callback_data=f"duel:{game_type}:{target_data}:10:{user.id}")],
                [InlineKeyboardButton(text="25 NC", callback_data=f"duel:{game_type}:{target_data}:25:{user.id}")],
                [InlineKeyboardButton(text="50 NC", callback_data=f"duel:{game_type}:{target_data}:50:{user.id}")],
                [InlineKeyboardButton(text="100 NC", callback_data=f"duel:{game_type}:{target_data}:100:{user.id}")],
                [InlineKeyboardButton(text="❌ Отмена", callback_data="close")]
            ])
        )
        await callback.answer()
        
    elif len(parts) == 5:
        # duel:game_type:target:bet:owner_id - create challenge
        game_type = parts[1]
        target_data = parts[2]
        bet = int(parts[3])
        
        # Determine if target is username or user_id
        target_user_id = None
        target_username = None
        target_user = None
        
        if target_data.isdigit():
            target_user_id = int(target_data)
        else:
            target_username = target_data
        
        # Delete selection message
        await callback.message.delete()
        
        # Create the challenge
        await _create_targeted_challenge(
            callback.message, user, target_user, target_user_id, target_username, game_type, bet, bot
        )
        await callback.answer()


def _extract_user_id_from_callback(callback_data: str) -> int | None:
    """Extract user_id from callback data if present."""
    parts = callback_data.split(":")
    # Format: game:action:user_id or bet:game:amount:user_id
    if len(parts) >= 3:
        try:
            return int(parts[-1])
        except ValueError:
            pass
    return None


def _verify_callback_user(callback: CallbackQuery, callback_data: str) -> bool:
    """Verify that the callback user matches the menu owner."""
    owner_id = _extract_user_id_from_callback(callback_data)
    if owner_id is None:
        return True  # No restriction
    return callback.from_user.id == owner_id


def _on_callback_interaction(callback: CallbackQuery):
    """Restart auto-delete timer after interaction."""
    import asyncio
    if callback.message:
        # Schedule new auto-delete timer
        asyncio.create_task(_auto_delete_message(callback.message, COMMAND_MESSAGE_LIFETIME))


@router.callback_query(F.data.startswith("game:menu"))
async def game_menu_callback(callback: CallbackQuery):
    """Return to game menu."""
    if not _verify_callback_user(callback, callback.data):
        await callback.answer("❌ Это не ваше меню!", show_alert=True)
        return
    
    _on_callback_interaction(callback)
    user_id = _extract_user_id_from_callback(callback.data) or callback.from_user.id
    
    await callback.message.edit_text(
        f"🎮 <b>Игровое меню</b>\n\n"
        f"Выберите игру:",
        reply_markup=game_menu(user_id)
    )
    await callback.answer()


@router.callback_query(F.data.startswith("game:balance"))
async def game_balance_callback(callback: CallbackQuery):
    """Show user's NC balance."""
    if not _verify_callback_user(callback, callback.data):
        await callback.answer("❌ Это не ваше меню!", show_alert=True)
        return
    
    _on_callback_interaction(callback)
    user = callback.from_user
    user_id = _extract_user_id_from_callback(callback.data) or user.id
    
    try:
        async with async_session() as session:
            game_service = GameService(session)
            balance = await game_service.get_balance(user.id)
            
            await callback.message.edit_text(
                f"💰 <b>Ваш баланс</b>\n\n"
                f"<b>{balance}</b> NC",
                reply_markup=game_menu(user_id)
            )
            await callback.answer()
    except Exception as e:
        logger.error(f"Error getting balance: {e}")
        await callback.answer("❌ Ошибка получения баланса")


@router.callback_query(F.data.startswith("game:daily"))
async def game_daily_callback(callback: CallbackQuery):
    """Claim daily NC bonus."""
    if not _verify_callback_user(callback, callback.data):
        await callback.answer("❌ Это не ваше меню!", show_alert=True)
        return
    
    _on_callback_interaction(callback)
    user = callback.from_user
    user_id = _extract_user_id_from_callback(callback.data) or user.id
    
    try:
        async with async_session() as session:
            game_service = GameService(session)
            success, amount = await game_service.claim_daily(
                user_id=user.id,
                first_name=user.first_name,
                username=user.username
            )
            
            if success:
                balance = await game_service.get_balance(user.id)
                await callback.message.edit_text(
                    f"🎁 <b>Ежедневный бонус</b>\n\n"
                    f"Вы получили <b>{amount}</b> NC!\n"
                    f"Баланс: <b>{balance}</b> NC",
                    reply_markup=game_menu(user_id)
                )
                await callback.answer("🎁 Бонус получен!")
            else:
                # amount contains remaining seconds
                hours = amount // 3600
                minutes = (amount % 3600) // 60
                await callback.answer(
                    f"⏰ Следующий бонус через {hours}ч {minutes}мин",
                    show_alert=True
                )
    except Exception as e:
        logger.error(f"Error claiming daily: {e}")
        await callback.answer("❌ Ошибка получения бонуса")


# ============== Slot Machine Handlers ==============

@router.callback_query(F.data.startswith("game:slots"))
async def game_slots_callback(callback: CallbackQuery):
    """Show slot machine bet selection."""
    if not _verify_callback_user(callback, callback.data):
        await callback.answer("❌ Это не ваше меню!", show_alert=True)
        return
    
    _on_callback_interaction(callback)
    user_id = _extract_user_id_from_callback(callback.data) or callback.from_user.id
    
    await callback.message.edit_text(
        f"🎰 <b>Слот-машина</b>\n\n"
        f"Выберите ставку:",
        reply_markup=bet_keyboard("slots", user_id=user_id)
    )
    await callback.answer()


@router.callback_query(F.data.startswith("bet:slots:"))
async def slot_bet_callback(callback: CallbackQuery, bot: Bot):
    """
    Handle slot machine bet and send slot emoji.
    
    Requirements: 9.1, 9.2, 9.6
    """
    # Verify user ownership - bet:slots:amount:user_id
    parts = callback.data.split(":")
    if len(parts) >= 4:
        try:
            owner_id = int(parts[3])
            if callback.from_user.id != owner_id:
                await callback.answer("❌ Это не ваше меню!", show_alert=True)
                return
        except ValueError:
            pass
    
    _on_callback_interaction(callback)
    user = callback.from_user
    
    try:
        bet = int(parts[2])
    except (ValueError, IndexError):
        await callback.answer("❌ Ошибка ставки")
        return
    
    try:
        async with async_session() as session:
            game_service = GameService(session)
            
            # Place bet
            success, message = await game_service.play_slots(
                user_id=user.id,
                bet=bet,
                first_name=user.first_name,
                username=user.username
            )
            
            if not success:
                await callback.answer(message, show_alert=True)
                return
            
            # Store pending bet
            _pending_slot_bets[user.id] = bet
            
            # Delete menu message
            await callback.message.delete()
            
            # Send slot machine dice
            slot_msg = await bot.send_dice(
                chat_id=callback.message.chat.id,
                emoji="🎰"
            )
            
            # Process result after animation (slot animation is ~2 seconds)
            import asyncio
            await asyncio.sleep(2.5)
            
            # Get result and process
            result = slot_msg.dice.value
            winnings, new_balance = await game_service.process_slot_result(
                user_id=user.id,
                bet=bet,
                result=result,
                first_name=user.first_name,
                username=user.username
            )
            
            # Clear pending bet
            _pending_slot_bets.pop(user.id, None)
            
            # Send result message
            if winnings > 0:
                result_text = (
                    f"🎰 <b>ВЫИГРЫШ!</b>\n\n"
                    f"Ставка: {bet} NC\n"
                    f"Выигрыш: <b>{winnings}</b> NC\n"
                    f"Баланс: {new_balance} NC"
                )
            else:
                result_text = (
                    f"🎰 <b>Не повезло...</b>\n\n"
                    f"Ставка: {bet} NC\n"
                    f"Баланс: {new_balance} NC"
                )
            
            await bot.send_message(
                chat_id=callback.message.chat.id,
                text=result_text,
                reply_markup=close_button(user.id)
            )
            
            await callback.answer()
            
    except Exception as e:
        logger.error(f"Error playing slots: {e}")
        _pending_slot_bets.pop(user.id, None)
        await callback.answer("❌ Ошибка игры")


# ============== RPS Handlers ==============

@router.callback_query(F.data.startswith("game:rps"))
async def game_rps_callback(callback: CallbackQuery):
    """Show RPS bet selection."""
    if not _verify_callback_user(callback, callback.data):
        await callback.answer("❌ Это не ваше меню!", show_alert=True)
        return
    
    _on_callback_interaction(callback)
    user_id = _extract_user_id_from_callback(callback.data) or callback.from_user.id
    
    await callback.message.edit_text(
        f"✊ <b>Камень-ножницы-бумага</b>\n\n"
        f"Выберите ставку для челленджа:",
        reply_markup=bet_keyboard("rps", user_id=user_id)
    )
    await callback.answer()


@router.callback_query(F.data.startswith("bet:rps:"))
async def rps_bet_callback(callback: CallbackQuery, bot: Bot):
    """
    Create RPS challenge.
    
    Requirements: 10.1, 10.2
    """
    import asyncio
    
    # Verify user ownership - bet:rps:amount:user_id
    parts = callback.data.split(":")
    if len(parts) >= 4:
        try:
            owner_id = int(parts[3])
            if callback.from_user.id != owner_id:
                await callback.answer("❌ Это не ваше меню!", show_alert=True)
                return
        except ValueError:
            pass
    
    _on_callback_interaction(callback)
    user = callback.from_user
    
    try:
        bet = int(parts[2])
    except (ValueError, IndexError):
        await callback.answer("❌ Ошибка ставки")
        return
    
    try:
        async with async_session() as session:
            game_service = GameService(session)
            
            # Create challenge
            success, message, challenge = await game_service.create_challenge(
                game_type="rps",
                challenger_id=user.id,
                bet=bet,
                first_name=user.first_name,
                username=user.username
            )
            
            if not success:
                await callback.answer(message, show_alert=True)
                return
            
            # Edit message to show challenge
            user_mention = f"<a href='tg://user?id={user.id}'>{user.first_name}</a>"
            await callback.message.edit_text(
                f"✊ <b>Челлендж КНБ</b>\n\n"
                f"Игрок: {user_mention}\n"
                f"Ставка: <b>{bet}</b> NC\n\n"
                f"Кто примет вызов?\n\n"
                f"<i>Вызов истечёт через 3 мин.</i>",
                reply_markup=challenge_keyboard("rps", challenge.id, bet, user.id)
            )
            
            # Auto-cancel after timeout
            asyncio.create_task(_auto_cancel_challenge(bot, callback.message, challenge.id, COMMAND_MESSAGE_LIFETIME))
            
            await callback.answer("✅ Челлендж создан!")
            
    except Exception as e:
        logger.error(f"Error creating RPS challenge: {e}")
        await callback.answer("❌ Ошибка создания челленджа")


@router.callback_query(F.data.startswith("challenge:accept:rps:"))
async def rps_accept_callback(callback: CallbackQuery, bot: Bot):
    """
    Accept RPS challenge.
    
    Requirements: 10.3
    """
    user = callback.from_user
    
    try:
        challenge_id = int(callback.data.split(":")[3])
    except (ValueError, IndexError):
        await callback.answer("❌ Ошибка данных")
        return
    
    try:
        async with async_session() as session:
            game_service = GameService(session)
            
            # Accept challenge
            success, message, challenge = await game_service.accept_challenge(
                challenge_id=challenge_id,
                opponent_id=user.id,
                first_name=user.first_name,
                username=user.username
            )
            
            if not success:
                await callback.answer(message, show_alert=True)
                return
            
            # Initialize RPS choices storage
            _rps_choices[challenge_id] = {}
            
            # Show choice keyboard to both players
            await callback.message.edit_text(
                f"✊ <b>Игра началась!</b>\n\n"
                f"Ставка: <b>{challenge.bet_amount}</b> NC\n\n"
                f"Оба игрока, выберите свой ход:",
                reply_markup=rps_choice_keyboard(challenge_id, challenge.challenger_id, challenge.opponent_id)
            )
            
            await callback.answer("✅ Челлендж принят! Выберите ход.")
            
    except Exception as e:
        logger.error(f"Error accepting RPS challenge: {e}")
        await callback.answer("❌ Ошибка принятия челленджа")


@router.callback_query(F.data.startswith("rps:choice:"))
async def rps_choice_callback(callback: CallbackQuery, bot: Bot):
    """
    Handle RPS choice.
    
    Requirements: 10.4, 10.5, 10.6
    """
    user = callback.from_user
    
    try:
        parts = callback.data.split(":")
        challenge_id = int(parts[2])
        choice = parts[3]
        # Get participant IDs from callback data if present
        if len(parts) >= 6:
            challenger_id = int(parts[4])
            opponent_id = int(parts[5])
            # Quick check before DB query
            if user.id not in (challenger_id, opponent_id):
                await callback.answer("❌ Вы не участник этой игры!", show_alert=True)
                return
    except (ValueError, IndexError):
        await callback.answer("❌ Ошибка данных")
        return
    
    if choice not in ("rock", "paper", "scissors"):
        await callback.answer("❌ Неверный выбор")
        return
    
    try:
        async with async_session() as session:
            game_service = GameService(session)
            
            # Get challenge
            challenge = await game_service.get_challenge(challenge_id)
            if not challenge:
                await callback.answer("❌ Челлендж не найден")
                return
            
            # Check if user is a participant
            if user.id not in (challenge.challenger_id, challenge.opponent_id):
                await callback.answer("❌ Вы не участник этой игры!", show_alert=True)
                return
            
            # Check if already made a choice
            if challenge_id not in _rps_choices:
                _rps_choices[challenge_id] = {}
            
            if user.id in _rps_choices[challenge_id]:
                await callback.answer("❌ Вы уже сделали выбор!", show_alert=True)
                return
            
            # Record choice
            _rps_choices[challenge_id][user.id] = choice
            choice_emoji = game_service.RPS_CHOICES[choice]
            await callback.answer(f"✅ Вы выбрали {choice_emoji}")
            
            # Check if both players made their choice
            if len(_rps_choices[challenge_id]) == 2:
                # Both players chose - resolve game
                challenger_choice = _rps_choices[challenge_id][challenge.challenger_id]
                opponent_choice = _rps_choices[challenge_id][challenge.opponent_id]
                
                # Determine winner
                result = game_service.resolve_rps(challenger_choice, opponent_choice)
                
                if result is None:
                    winner_id = None
                elif result == 1:
                    winner_id = challenge.challenger_id
                else:
                    winner_id = challenge.opponent_id
                
                # Resolve challenge and distribute winnings
                success, msg, winner_balance, loser_balance = await game_service.resolve_challenge(
                    challenge_id=challenge_id,
                    winner_id=winner_id
                )
                
                # Clean up choices
                del _rps_choices[challenge_id]
                
                # Format result message
                challenger_emoji = game_service.RPS_CHOICES[challenger_choice]
                opponent_emoji = game_service.RPS_CHOICES[opponent_choice]
                
                if winner_id is None:
                    result_text = (
                        f"✊ <b>Ничья!</b>\n\n"
                        f"{challenger_emoji} vs {opponent_emoji}\n\n"
                        f"Ставки возвращены обоим игрокам."
                    )
                else:
                    winner_name = challenge.challenger_name if winner_id == challenge.challenger_id else challenge.opponent_name
                    winner_name = winner_name or "Победитель"
                    total_win = challenge.bet_amount * 2
                    result_text = (
                        f"✊ <b>{winner_name} победил!</b>\n\n"
                        f"{challenger_emoji} vs {opponent_emoji}\n\n"
                        f"Выигрыш: <b>{total_win}</b> NC"
                    )
                
                await callback.message.edit_text(
                    result_text,
                    reply_markup=close_button()
                )
            
    except Exception as e:
        logger.error(f"Error processing RPS choice: {e}")
        await callback.answer("❌ Ошибка обработки хода")


# ============== Dice Handlers ==============

@router.callback_query(F.data.startswith("game:dice"))
async def game_dice_callback(callback: CallbackQuery):
    """Show dice bet selection."""
    if not _verify_callback_user(callback, callback.data):
        await callback.answer("❌ Это не ваше меню!", show_alert=True)
        return
    
    _on_callback_interaction(callback)
    user_id = _extract_user_id_from_callback(callback.data) or callback.from_user.id
    
    await callback.message.edit_text(
        f"🎲 <b>Кости</b>\n\n"
        f"Выберите ставку для челленджа:",
        reply_markup=bet_keyboard("dice", user_id=user_id)
    )
    await callback.answer()


@router.callback_query(F.data.startswith("bet:dice:"))
async def dice_bet_callback(callback: CallbackQuery, bot: Bot):
    """
    Create dice challenge.
    
    Requirements: 11.1, 11.2
    """
    import asyncio
    
    # Verify user ownership - bet:dice:amount:user_id
    parts = callback.data.split(":")
    if len(parts) >= 4:
        try:
            owner_id = int(parts[3])
            if callback.from_user.id != owner_id:
                await callback.answer("❌ Это не ваше меню!", show_alert=True)
                return
        except ValueError:
            pass
    
    _on_callback_interaction(callback)
    user = callback.from_user
    
    try:
        bet = int(parts[2])
    except (ValueError, IndexError):
        await callback.answer("❌ Ошибка ставки")
        return
    
    try:
        async with async_session() as session:
            game_service = GameService(session)
            
            # Create challenge
            success, message, challenge = await game_service.create_challenge(
                game_type="dice",
                challenger_id=user.id,
                bet=bet,
                first_name=user.first_name,
                username=user.username
            )
            
            if not success:
                await callback.answer(message, show_alert=True)
                return
            
            # Edit message to show challenge
            user_mention = f"<a href='tg://user?id={user.id}'>{user.first_name}</a>"
            await callback.message.edit_text(
                f"🎲 <b>Челлендж Кости</b>\n\n"
                f"Игрок: {user_mention}\n"
                f"Ставка: <b>{bet}</b> NC\n\n"
                f"Кто примет вызов?\n\n"
                f"<i>Вызов истечёт через 3 мин.</i>",
                reply_markup=challenge_keyboard("dice", challenge.id, bet, user.id)
            )
            
            # Auto-cancel after timeout
            asyncio.create_task(_auto_cancel_challenge(bot, callback.message, challenge.id, COMMAND_MESSAGE_LIFETIME))
            
            await callback.answer("✅ Челлендж создан!")
            
    except Exception as e:
        logger.error(f"Error creating dice challenge: {e}")
        await callback.answer("❌ Ошибка создания челленджа")


@router.callback_query(F.data.startswith("challenge:accept:dice:"))
async def dice_accept_callback(callback: CallbackQuery, bot: Bot):
    """
    Accept dice challenge and play.
    
    Requirements: 11.3, 11.4, 11.5, 11.6
    """
    user = callback.from_user
    
    try:
        challenge_id = int(callback.data.split(":")[3])
    except (ValueError, IndexError):
        await callback.answer("❌ Ошибка данных")
        return
    
    try:
        async with async_session() as session:
            game_service = GameService(session)
            
            # Accept challenge
            success, message, challenge = await game_service.accept_challenge(
                challenge_id=challenge_id,
                opponent_id=user.id,
                first_name=user.first_name,
                username=user.username
            )
            
            if not success:
                await callback.answer(message, show_alert=True)
                return
            
            # Delete challenge message
            await callback.message.delete()
            
            # Send dice for challenger
            dice1 = await bot.send_dice(
                chat_id=callback.message.chat.id,
                emoji="🎲"
            )
            
            # Small delay between dice
            import asyncio
            await asyncio.sleep(0.5)
            
            # Send dice for opponent
            dice2 = await bot.send_dice(
                chat_id=callback.message.chat.id,
                emoji="🎲"
            )
            
            # Wait for dice animation
            await asyncio.sleep(3)
            
            # Get results
            challenger_roll = dice1.dice.value
            opponent_roll = dice2.dice.value
            
            # Determine winner
            if challenger_roll > opponent_roll:
                winner_id = challenge.challenger_id
            elif opponent_roll > challenger_roll:
                winner_id = challenge.opponent_id
            else:
                winner_id = None  # Draw
            
            # Resolve challenge
            success, msg, winner_balance, loser_balance = await game_service.resolve_challenge(
                challenge_id=challenge_id,
                winner_id=winner_id
            )
            
            # Format result message
            challenger_name = challenge.challenger_name or "Игрок 1"
            opponent_name = challenge.opponent_name or "Игрок 2"
            
            if winner_id is None:
                result_text = (
                    f"🎲 <b>Ничья!</b>\n\n"
                    f"{challenger_name}: {challenger_roll}\n"
                    f"{opponent_name}: {opponent_roll}\n\n"
                    f"Ставки возвращены обоим игрокам."
                )
            else:
                winner_name = challenger_name if winner_id == challenge.challenger_id else opponent_name
                total_win = challenge.bet_amount * 2
                result_text = (
                    f"🎲 <b>{winner_name} победил!</b>\n\n"
                    f"{challenger_name}: {challenger_roll}\n"
                    f"{opponent_name}: {opponent_roll}\n\n"
                    f"Выигрыш: <b>{total_win}</b> NC"
                )
            
            await bot.send_message(
                chat_id=callback.message.chat.id,
                text=result_text,
                reply_markup=close_button()
            )
            
            await callback.answer()
            
    except Exception as e:
        logger.error(f"Error playing dice: {e}")
        await callback.answer("❌ Ошибка игры")


# ============== Challenge Cancel Handler ==============

@router.callback_query(F.data.startswith("challenge:cancel:"))
async def challenge_cancel_callback(callback: CallbackQuery):
    """
    Cancel a pending challenge.
    
    Only the challenger can cancel their own challenge.
    """
    user = callback.from_user
    parts = callback.data.split(":")
    
    try:
        challenge_id = int(parts[2])
        # Check if challenger_id is in callback data
        if len(parts) >= 4:
            owner_id = int(parts[3])
            if user.id != owner_id:
                await callback.answer("❌ Только создатель может отменить!", show_alert=True)
                return
    except (ValueError, IndexError):
        await callback.answer("❌ Ошибка данных")
        return
    
    try:
        async with async_session() as session:
            game_service = GameService(session)
            
            # Get challenge to verify ownership
            challenge = await game_service.get_challenge(challenge_id)
            if not challenge:
                await callback.answer("❌ Челлендж не найден")
                return
            
            if challenge.challenger_id != user.id:
                await callback.answer("❌ Только создатель может отменить челлендж!", show_alert=True)
                return
            
            # Cancel challenge
            success, message = await game_service.cancel_challenge(challenge_id)
            
            if success:
                # Delete the message instead of editing
                try:
                    await callback.message.delete()
                except Exception:
                    await callback.message.edit_text(
                        f"❌ <b>Челлендж отменён</b>\n\nСтавка возвращена.",
                        reply_markup=close_button()
                    )
                await callback.answer("✅ Челлендж отменён, ставка возвращена")
            else:
                await callback.answer(message, show_alert=True)
                
    except Exception as e:
        logger.error(f"Error canceling challenge: {e}")
        await callback.answer("❌ Ошибка отмены челленджа")


# ============== Chat Statistics Handlers ==============

@router.message(Command("stats"), ChatFilter())
async def stats_command(message: Message):
    """
    Handle /stats command - show statistics menu.
    
    Sends response to user's DM for privacy.
    
    Requirements: 13.1-13.9
    """
    # Check if stats are enabled
    if not is_stats_enabled():
        try:
            await message.delete()
        except Exception:
            pass
        return
    
    user = message.from_user
    if not user:
        return
    
    await _send_ephemeral(
        message,
        f"📊 <b>Статистика чата</b>\n\n"
        f"👤 {user.first_name}, выберите период:",
        reply_markup=chat_stats_menu(user.id)
    )


@router.message(Command("top"), ChatFilter())
async def top_command(message: Message):
    """
    Handle /top command - show leaderboard menu.
    
    Sends response to user's DM for privacy.
    
    Requirements: 13.1-13.9
    """
    # Check if stats are enabled
    if not is_stats_enabled():
        try:
            await message.delete()
        except Exception:
            pass
        return
    
    user = message.from_user
    if not user:
        return
    
    await _send_ephemeral(
        message,
        f"🏆 <b>Топ чата</b>\n\n"
        f"👤 {user.first_name}, выберите категорию:",
        reply_markup=chat_top_menu(user.id)
    )


def _verify_stats_callback_user(callback: CallbackQuery, callback_data: str) -> bool:
    """Verify that the callback user matches the menu owner for stats."""
    parts = callback_data.split(":")
    if len(parts) >= 3:
        try:
            owner_id = int(parts[-1])
            return callback.from_user.id == owner_id
        except ValueError:
            pass
    return True


@router.callback_query(F.data.startswith("chatstats:menu:"))
async def chat_stats_menu_callback(callback: CallbackQuery):
    """Return to chat stats menu."""
    if not _verify_stats_callback_user(callback, callback.data):
        await callback.answer("❌ Это не ваше меню!", show_alert=True)
        return
    
    _on_callback_interaction(callback)
    user_id = int(callback.data.split(":")[-1])
    
    await callback.message.edit_text(
        f"📊 <b>Статистика чата</b>\n\n"
        f"Выберите период:",
        reply_markup=chat_stats_menu(user_id)
    )
    await callback.answer()


@router.callback_query(F.data.startswith("chatstats:"))
async def chat_stats_period_callback(callback: CallbackQuery):
    """
    Handle chat statistics period selection.
    
    Shows message statistics for the selected period.
    
    Requirements: 13.1-13.9
    """
    if not _verify_stats_callback_user(callback, callback.data):
        await callback.answer("❌ Это не ваше меню!", show_alert=True)
        return
    
    _on_callback_interaction(callback)
    parts = callback.data.split(":")
    if len(parts) < 3:
        await callback.answer("❌ Ошибка данных")
        return
    
    period = parts[1]
    user_id = int(parts[2])
    
    # Skip if it's the menu callback (already handled above)
    if period == "menu":
        return
    
    # Map period to display name
    period_names = {
        "today": "Сегодня",
        "week": "Неделя",
        "month": "Месяц",
        "all": "Всё время"
    }
    
    if period not in period_names:
        await callback.answer("❌ Неверный период")
        return
    
    try:
        async with async_session() as session:
            stats_service = StatsService(session)
            stats = await stats_service.get_message_stats(period)
            
            text = (
                f"📊 <b>Статистика: {period_names[period]}</b>\n\n"
                f"💬 Всего сообщений: <b>{stats.total_messages}</b>\n"
                f"🤬 С матом: <b>{stats.messages_with_profanity}</b>\n"
                f"⚔️ Конфликтных: <b>{stats.messages_with_conflict}</b>\n"
                f"👥 Уникальных пользователей: <b>{stats.unique_users}</b>"
            )
            
            await callback.message.edit_text(
                text,
                reply_markup=chat_stats_back(user_id)
            )
            await callback.answer()
            
    except Exception as e:
        logger.error(f"Error getting chat stats: {e}")
        await callback.answer("❌ Ошибка получения статистики")


@router.callback_query(F.data.startswith("chattop:menu:"))
async def chat_top_menu_callback(callback: CallbackQuery):
    """Return to chat top menu."""
    if not _verify_stats_callback_user(callback, callback.data):
        await callback.answer("❌ Это не ваше меню!", show_alert=True)
        return
    
    _on_callback_interaction(callback)
    user_id = int(callback.data.split(":")[-1])
    
    await callback.message.edit_text(
        f"🏆 <b>Топ чата</b>\n\n"
        f"Выберите категорию:",
        reply_markup=chat_top_menu(user_id)
    )
    await callback.answer()


@router.callback_query(F.data.startswith("chattop:profanity:"))
async def chat_top_profanity_callback(callback: CallbackQuery):
    """
    Handle profanity leaderboard selection.
    
    Requirements: 13.1-13.9
    """
    if not _verify_stats_callback_user(callback, callback.data):
        await callback.answer("❌ Это не ваше меню!", show_alert=True)
        return
    
    _on_callback_interaction(callback)
    parts = callback.data.split(":")
    
    # Check if period is specified: chattop:profanity:period:user_id
    if len(parts) == 4:
        period = parts[2]
        user_id = int(parts[3])
        await _show_profanity_leaderboard(callback, period, user_id)
    else:
        # Show period selection: chattop:profanity:user_id
        user_id = int(parts[2])
        await callback.message.edit_text(
            f"🏆 <b>Топ по мату</b>\n\n"
            f"Выберите период:",
            reply_markup=chat_top_period_menu("profanity", user_id)
        )
        await callback.answer()


async def _show_profanity_leaderboard(callback: CallbackQuery, period: str, user_id: int):
    """Show profanity leaderboard for the selected period."""
    period_names = {
        "today": "Сегодня",
        "week": "Неделя",
        "month": "Месяц",
        "all": "Всё время"
    }
    
    if period not in period_names:
        await callback.answer("❌ Неверный период")
        return
    
    try:
        async with async_session() as session:
            stats_service = StatsService(session)
            leaderboard = await stats_service.get_profanity_leaderboard(period, limit=10)
            
            if not leaderboard:
                text = (
                    f"🏆 <b>Топ по мату: {period_names[period]}</b>\n\n"
                    f"Пока никто не матерился 😇"
                )
            else:
                lines = [f"🏆 <b>Топ по мату: {period_names[period]}</b>\n"]
                for i, entry in enumerate(leaderboard, 1):
                    medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else f"{i}."
                    name = entry.first_name
                    if entry.username:
                        name = f"@{entry.username}"
                    lines.append(f"{medal} {name}: <b>{entry.count}</b>")
                text = "\n".join(lines)
            
            await callback.message.edit_text(
                text,
                reply_markup=chat_top_back("profanity", user_id)
            )
            await callback.answer()
            
    except Exception as e:
        logger.error(f"Error getting profanity leaderboard: {e}")
        await callback.answer("❌ Ошибка получения топа")


@router.callback_query(F.data.startswith("chattop:conflicts:"))
async def chat_top_conflicts_callback(callback: CallbackQuery):
    """
    Handle conflicts leaderboard selection.
    
    Requirements: 13.1-13.9
    """
    if not _verify_stats_callback_user(callback, callback.data):
        await callback.answer("❌ Это не ваше меню!", show_alert=True)
        return
    
    _on_callback_interaction(callback)
    parts = callback.data.split(":")
    
    # Check if period is specified: chattop:conflicts:period:user_id
    if len(parts) == 4:
        period = parts[2]
        user_id = int(parts[3])
        await _show_conflicts_leaderboard(callback, period, user_id)
    else:
        # Show period selection: chattop:conflicts:user_id
        user_id = int(parts[2])
        await callback.message.edit_text(
            f"⚔️ <b>Топ по срачам</b>\n\n"
            f"Выберите период:",
            reply_markup=chat_top_period_menu("conflicts", user_id)
        )
        await callback.answer()


async def _show_conflicts_leaderboard(callback: CallbackQuery, period: str, user_id: int):
    """Show conflicts leaderboard for the selected period."""
    period_names = {
        "today": "Сегодня",
        "week": "Неделя",
        "month": "Месяц",
        "all": "Всё время"
    }
    
    if period not in period_names:
        await callback.answer("❌ Неверный период")
        return
    
    try:
        async with async_session() as session:
            stats_service = StatsService(session)
            leaderboard = await stats_service.get_conflict_leaderboard(period, limit=10)
            
            if not leaderboard:
                text = (
                    f"⚔️ <b>Топ по срачам: {period_names[period]}</b>\n\n"
                    f"Пока все дружат 🤝"
                )
            else:
                lines = [f"⚔️ <b>Топ по срачам: {period_names[period]}</b>\n"]
                lines.append("<i>По количеству участий в конфликтах</i>\n")
                for i, entry in enumerate(leaderboard, 1):
                    medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else f"{i}."
                    name = entry.first_name
                    if entry.username:
                        name = f"@{entry.username}"
                    lines.append(f"{medal} {name}: <b>{entry.count}</b> конфл.")
                text = "\n".join(lines)
            
            await callback.message.edit_text(
                text,
                reply_markup=chat_top_back("conflicts", user_id)
            )
            await callback.answer()
            
    except Exception as e:
        logger.error(f"Error getting conflicts leaderboard: {e}")
        await callback.answer("❌ Ошибка получения топа")


@router.callback_query(F.data.startswith("chattop:messages:"))
async def chat_top_messages_callback(callback: CallbackQuery):
    """
    Handle messages leaderboard selection.
    
    Requirements: 13.1-13.9
    """
    if not _verify_stats_callback_user(callback, callback.data):
        await callback.answer("❌ Это не ваше меню!", show_alert=True)
        return
    
    _on_callback_interaction(callback)
    parts = callback.data.split(":")
    
    # Check if period is specified: chattop:messages:period:user_id
    if len(parts) == 4:
        period = parts[2]
        user_id = int(parts[3])
        await _show_messages_leaderboard(callback, period, user_id)
    else:
        # Show period selection: chattop:messages:user_id
        user_id = int(parts[2])
        await callback.message.edit_text(
            f"💬 <b>Топ по сообщениям</b>\n\n"
            f"Выберите период:",
            reply_markup=chat_top_period_menu("messages", user_id)
        )
        await callback.answer()


async def _show_messages_leaderboard(callback: CallbackQuery, period: str, user_id: int):
    """Show messages leaderboard for the selected period."""
    period_names = {
        "today": "Сегодня",
        "week": "Неделя",
        "month": "Месяц",
        "all": "Всё время"
    }
    
    if period not in period_names:
        await callback.answer("❌ Неверный период")
        return
    
    try:
        async with async_session() as session:
            stats_service = StatsService(session)
            leaderboard = await stats_service.get_messages_leaderboard(period, limit=10)
            
            if not leaderboard:
                text = (
                    f"💬 <b>Топ по сообщениям: {period_names[period]}</b>\n\n"
                    f"Пока никто не писал 🤫"
                )
            else:
                lines = [f"💬 <b>Топ по сообщениям: {period_names[period]}</b>\n"]
                for i, entry in enumerate(leaderboard, 1):
                    medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else f"{i}."
                    name = entry.first_name
                    if entry.username:
                        name = f"@{entry.username}"
                    lines.append(f"{medal} {name}: <b>{entry.count}</b>")
                text = "\n".join(lines)
            
            await callback.message.edit_text(
                text,
                reply_markup=chat_top_back("messages", user_id)
            )
            await callback.answer()
            
    except Exception as e:
        logger.error(f"Error getting messages leaderboard: {e}")
        await callback.answer("❌ Ошибка получения топа")


# ============== Conflict Handlers ==============

@router.message(Command("conflict"), ChatFilter())
async def conflict_command(message: Message):
    """
    Handle /conflict command - show conflict history menu.
    
    Shows detected conflicts with reasons and participants.
    """
    user = message.from_user
    if not user:
        return
    
    # Delete the command message to keep chat clean
    try:
        await message.delete()
    except Exception:
        pass
    
    await message.answer(
        f"⚔️ <b>История конфликтов</b>\n\n"
        f"👤 {user.first_name}, выберите действие:",
        reply_markup=conflict_menu(user.id)
    )


@router.callback_query(F.data.startswith("conflict:menu:"))
async def conflict_menu_callback(callback: CallbackQuery):
    """Return to conflict menu."""
    parts = callback.data.split(":")
    try:
        user_id = int(parts[2])
    except (ValueError, IndexError):
        await callback.answer("❌ Ошибка")
        return
    
    if callback.from_user.id != user_id:
        await callback.answer("❌ Это не ваше меню!", show_alert=True)
        return
    
    _on_callback_interaction(callback)
    await callback.message.edit_text(
        f"⚔️ <b>История конфликтов</b>\n\n"
        f"Выберите действие:",
        reply_markup=conflict_menu(user_id)
    )
    await callback.answer()


@router.callback_query(F.data.startswith("conflict:list:"))
async def conflict_list_callback(callback: CallbackQuery):
    """Show list of recent conflicts."""
    parts = callback.data.split(":")
    try:
        user_id = int(parts[2])
        page = int(parts[3]) if len(parts) > 3 else 0
    except (ValueError, IndexError):
        await callback.answer("❌ Ошибка")
        return
    
    if callback.from_user.id != user_id:
        await callback.answer("❌ Это не ваше меню!", show_alert=True)
        return
    
    _on_callback_interaction(callback)
    try:
        async with async_session() as session:
            from sqlalchemy import select, desc
            
            result = await session.execute(
                select(Conflict).order_by(desc(Conflict.detected_at)).limit(50)
            )
            conflicts = result.scalars().all()
            
            if not conflicts:
                await callback.message.edit_text(
                    f"⚔️ <b>История конфликтов</b>\n\n"
                    f"Конфликтов пока не обнаружено 🕊️",
                    reply_markup=conflict_menu(user_id)
                )
            else:
                await callback.message.edit_text(
                    f"⚔️ <b>Последние конфликты</b>\n\n"
                    f"Выберите конфликт для подробностей:",
                    reply_markup=conflict_list_keyboard(conflicts, user_id, page)
                )
            
            await callback.answer()
            
    except Exception as e:
        logger.error(f"Error getting conflicts: {e}")
        await callback.answer("❌ Ошибка получения списка")


@router.callback_query(F.data.startswith("conflict:view:"))
async def conflict_view_callback(callback: CallbackQuery):
    """Show conflict details."""
    parts = callback.data.split(":")
    try:
        conflict_id = int(parts[2])
        user_id = int(parts[3])
    except (ValueError, IndexError):
        await callback.answer("❌ Ошибка")
        return
    
    if callback.from_user.id != user_id:
        await callback.answer("❌ Это не ваше меню!", show_alert=True)
        return
    
    _on_callback_interaction(callback)
    try:
        async with async_session() as session:
            result = await session.execute(
                select(Conflict).where(Conflict.id == conflict_id)
            )
            conflict = result.scalar_one_or_none()
            
            if not conflict:
                await callback.answer("❌ Конфликт не найден")
                return
            
            # Format participants
            participants_text = ""
            if conflict.participants:
                for p in conflict.participants:
                    name = p.get("first_name", "Unknown")
                    username = p.get("username")
                    if username:
                        participants_text += f"• @{username} ({name})\n"
                    else:
                        participants_text += f"• {name}\n"
            else:
                participants_text = "Не определены"
            
            # Format sample messages
            messages_text = ""
            if conflict.sample_messages:
                for msg in conflict.sample_messages[:3]:
                    messages_text += f"💬 {msg}\n"
            
            # Format date
            date_str = conflict.detected_at.strftime("%d.%m.%Y %H:%M") if conflict.detected_at else "Неизвестно"
            
            text = (
                f"⚔️ <b>Конфликт #{conflict.id}</b>\n\n"
                f"📅 <b>Дата:</b> {date_str}\n\n"
                f"📝 <b>Причина:</b>\n{conflict.reason}\n\n"
                f"👥 <b>Участники:</b>\n{participants_text}\n"
            )
            
            if messages_text:
                text += f"💬 <b>Примеры сообщений:</b>\n{messages_text}"
            
            await callback.message.edit_text(
                text,
                reply_markup=conflict_back(user_id)
            )
            await callback.answer()
            
    except Exception as e:
        logger.error(f"Error viewing conflict: {e}")
        await callback.answer("❌ Ошибка просмотра")


@router.callback_query(F.data.startswith("conflict:top:"))
async def conflict_top_callback(callback: CallbackQuery):
    """Show top conflict participants (by number of conflicts)."""
    parts = callback.data.split(":")
    try:
        user_id = int(parts[2])
    except (ValueError, IndexError):
        await callback.answer("❌ Ошибка")
        return
    
    if callback.from_user.id != user_id:
        await callback.answer("❌ Это не ваше меню!", show_alert=True)
        return
    
    _on_callback_interaction(callback)
    try:
        async with async_session() as session:
            # Get users with most conflicts
            result = await session.execute(
                select(User)
                .where(User.conflict_count > 0)
                .order_by(User.conflict_count.desc())
                .limit(10)
            )
            users = result.scalars().all()
            
            if not users:
                text = (
                    f"🏆 <b>Топ срачеров</b>\n\n"
                    f"Пока все дружат 🤝"
                )
            else:
                lines = [f"🏆 <b>Топ срачеров</b>\n"]
                lines.append("<i>По количеству участий в конфликтах</i>\n")
                
                for i, user in enumerate(users, 1):
                    medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else f"{i}."
                    name = user.first_name
                    if user.username:
                        name = f"@{user.username}"
                    lines.append(f"{medal} {name}: <b>{user.conflict_count}</b> конфл.")
                
                text = "\n".join(lines)
            
            await callback.message.edit_text(
                text,
                reply_markup=conflict_back(user_id)
            )
            await callback.answer()
            
    except Exception as e:
        logger.error(f"Error getting conflict top: {e}")
        await callback.answer("❌ Ошибка получения топа")



# ============== Personal Stats Handlers (/me) ==============

@router.message(Command("me"), ChatFilter())
async def me_command(message: Message):
    """
    Handle /me command - show personal statistics menu.
    
    Sends response in the group chat with auto-delete.
    """
    import asyncio
    
    # Check if stats are enabled
    if not is_stats_enabled():
        try:
            await message.delete()
        except Exception:
            pass
        return
    
    user = message.from_user
    if not user:
        return
    
    # Check cooldown
    allowed, remaining = _check_cooldown(user.id)
    if not allowed:
        try:
            await message.delete()
        except Exception:
            pass
        return
    
    # Set cooldown and delete previous message
    _set_cooldown(user.id)
    await _delete_user_last_message(message.bot, user.id)
    
    # Delete the command message
    try:
        await message.delete()
    except Exception:
        pass
    
    # Get quick stats preview
    try:
        async with async_session() as session:
            stats_service = PersonalStatsService(session)
            stats = await stats_service.get_personal_stats(user.id)
            
            if stats:
                karma_bar = _get_karma_bar(stats.karma)
                preview = (
                    f"👤 <b>{user.first_name}</b>\n\n"
                    f"{stats.karma_level} Карма: {stats.karma:.0f}/100\n"
                    f"{karma_bar}\n\n"
                    f"Выберите раздел:"
                )
            else:
                preview = (
                    f"👤 <b>{user.first_name}</b>\n\n"
                    f"Вы ещё не зарегистрированы в системе.\n"
                    f"Напишите что-нибудь в чат!"
                )
            
            # Send in group chat
            sent_msg = await message.answer(
                text=preview,
                reply_markup=me_menu(user.id)
            )
            # Track and schedule auto-delete
            _track_user_message(user.id, message.chat.id, sent_msg.message_id)
            asyncio.create_task(_auto_delete_message(sent_msg, COMMAND_MESSAGE_LIFETIME))
            
    except Exception as e:
        logger.error(f"Error in /me command: {e}")


def _get_karma_bar(karma: float) -> str:
    """Generate visual karma bar."""
    filled = int(karma / 10)
    empty = 10 - filled
    return "▓" * filled + "░" * empty


@router.callback_query(F.data.startswith("me:menu:"))
async def me_menu_callback(callback: CallbackQuery):
    """Return to personal stats menu."""
    parts = callback.data.split(":")
    try:
        user_id = int(parts[2])
    except (ValueError, IndexError):
        await callback.answer("❌ Ошибка")
        return
    
    if callback.from_user.id != user_id:
        await callback.answer("❌ Это не ваше меню!", show_alert=True)
        return
    
    _on_callback_interaction(callback)
    user = callback.from_user
    
    try:
        async with async_session() as session:
            stats_service = PersonalStatsService(session)
            stats = await stats_service.get_personal_stats(user.id)
            
            if stats:
                karma_bar = _get_karma_bar(stats.karma)
                preview = (
                    f"👤 <b>{user.first_name}</b>\n\n"
                    f"{stats.karma_level} Карма: {stats.karma:.0f}/100\n"
                    f"{karma_bar}\n\n"
                    f"Выберите раздел:"
                )
            else:
                preview = f"👤 <b>{user.first_name}</b>\n\nВыберите раздел:"
            
            await callback.message.edit_text(preview, reply_markup=me_menu(user_id))
            await callback.answer()
            
    except Exception as e:
        logger.error(f"Error in me menu: {e}")
        await callback.answer("❌ Ошибка")


@router.callback_query(F.data.startswith("me:stats:"))
async def me_stats_callback(callback: CallbackQuery):
    """Show detailed personal statistics."""
    parts = callback.data.split(":")
    try:
        user_id = int(parts[2])
    except (ValueError, IndexError):
        await callback.answer("❌ Ошибка")
        return
    
    if callback.from_user.id != user_id:
        await callback.answer("❌ Это не ваше меню!", show_alert=True)
        return
    
    _on_callback_interaction(callback)
    try:
        async with async_session() as session:
            stats_service = PersonalStatsService(session)
            stats = await stats_service.get_personal_stats(user_id)
            
            if not stats:
                await callback.answer("❌ Статистика не найдена")
                return
            
            karma_bar = _get_karma_bar(stats.karma)
            
            text = (
                f"📊 <b>Моя статистика</b>\n\n"
                f"👤 <b>{stats.first_name}</b>"
            )
            if stats.username:
                text += f" (@{stats.username})"
            text += "\n\n"
            
            text += (
                f"<b>🎭 Карма:</b> {stats.karma:.0f}/100 {stats.karma_level}\n"
                f"{karma_bar}\n\n"
                f"<b>📈 Активность:</b>\n"
                f"• Сообщений: {stats.total_messages}\n"
                f"• Дней в чате: {stats.days_in_chat}\n\n"
                f"<b>😈 Поведение:</b>\n"
                f"• Матов: {stats.profanity_count}\n"
                f"• Конфликтов: {stats.conflict_count}\n\n"
                f"<b>💰 Экономика:</b>\n"
                f"• Nokta Coins: {stats.nc_balance} NC"
            )
            
            await callback.message.edit_text(text, reply_markup=me_back(user_id))
            await callback.answer()
            
    except Exception as e:
        logger.error(f"Error getting personal stats: {e}")
        await callback.answer("❌ Ошибка получения статистики")


@router.callback_query(F.data.startswith("me:conflicts:"))
async def me_conflicts_callback(callback: CallbackQuery):
    """Show user's conflict partners."""
    parts = callback.data.split(":")
    try:
        user_id = int(parts[2])
    except (ValueError, IndexError):
        await callback.answer("❌ Ошибка")
        return
    
    if callback.from_user.id != user_id:
        await callback.answer("❌ Это не ваше меню!", show_alert=True)
        return
    
    _on_callback_interaction(callback)
    try:
        async with async_session() as session:
            stats_service = PersonalStatsService(session)
            stats = await stats_service.get_personal_stats(user_id)
            
            if not stats:
                await callback.answer("❌ Статистика не найдена")
                return
            
            text = f"⚔️ <b>Мои срачи</b>\n\n"
            
            if stats.conflict_count == 0:
                text += "Вы ещё ни с кем не срались! 🕊️\n\nТак держать!"
            else:
                text += f"Всего конфликтов: <b>{stats.conflict_count}</b>\n\n"
                
                if stats.conflict_partners:
                    text += "<b>Чаще всего срётесь с:</b>\n"
                    for i, (name, count) in enumerate(stats.conflict_partners, 1):
                        medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else f"{i}."
                        text += f"{medal} {name}: {count} раз\n"
                else:
                    text += "<i>Партнёры по срачам не определены</i>"
            
            await callback.message.edit_text(text, reply_markup=me_back(user_id))
            await callback.answer()
            
    except Exception as e:
        logger.error(f"Error getting conflict partners: {e}")
        await callback.answer("❌ Ошибка получения данных")


@router.callback_query(F.data.startswith("me:karma:"))
async def me_karma_callback(callback: CallbackQuery):
    """Update and show karma."""
    parts = callback.data.split(":")
    try:
        user_id = int(parts[2])
    except (ValueError, IndexError):
        await callback.answer("❌ Ошибка")
        return
    
    if callback.from_user.id != user_id:
        await callback.answer("❌ Это не ваше меню!", show_alert=True)
        return
    
    _on_callback_interaction(callback)
    try:
        async with async_session() as session:
            stats_service = PersonalStatsService(session)
            
            # Update karma
            new_karma = await stats_service.update_karma(user_id)
            
            # Get updated stats
            stats = await stats_service.get_personal_stats(user_id)
            
            if not stats:
                await callback.answer("❌ Пользователь не найден")
                return
            
            karma_bar = _get_karma_bar(new_karma)
            
            # Determine karma trend
            text = (
                f"🔄 <b>Карма обновлена!</b>\n\n"
                f"Текущая карма: <b>{new_karma:.0f}</b>/100\n"
                f"{karma_bar}\n\n"
                f"Уровень: {stats.karma_level}\n\n"
                f"<i>Карма растёт если вы не участвуете в срачах и не материтесь. "
                f"Каждый конфликт снижает карму на 5, каждый мат на 1.</i>"
            )
            
            await callback.message.edit_text(text, reply_markup=me_back(user_id))
            await callback.answer("✅ Карма обновлена!")
            
    except Exception as e:
        logger.error(f"Error updating karma: {e}")
        await callback.answer("❌ Ошибка обновления кармы")

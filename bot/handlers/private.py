"""Private chat handlers for admin panel."""

import logging

from aiogram import Router, F
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery
from sqlalchemy import select

from bot.config import settings
from bot.filters.auth import AdminFilter
from bot.keyboards.inline import (
    admin_menu, moderation_menu, stats_menu, giveaway_menu, promocode_menu,
    users_list, ban_user_actions, mute_user_actions, moderator_actions,
    promocode_list, promocode_actions, giveaway_list, giveaway_actions,
    back_to_admin, close_button, add_moderator_button, settings_menu
)
from bot.models.base import async_session
from bot.services.moderation import ModerationService
from bot.services.game import GameService
from bot.services.giveaway import GiveawayService
from bot.services.stats import StatsService
from bot.services.settings import SettingsService

logger = logging.getLogger(__name__)

router = Router()


# ==================== FSM States ====================


class AdminStates(StatesGroup):
    """States for admin panel FSM."""
    waiting_for_moderator_id = State()
    waiting_for_promocode_code = State()
    waiting_for_promocode_amount = State()
    waiting_for_promocode_max_uses = State()
    waiting_for_giveaway_prize_type = State()
    waiting_for_giveaway_prize_amount = State()
    waiting_for_giveaway_prize_description = State()
    waiting_for_giveaway_winner_count = State()
    waiting_for_giveaway_prize_distribution = State()
    waiting_for_giveaway_custom_prizes = State()
    waiting_for_giveaway_duration = State()
    # NC giving states
    waiting_for_nc_user_id = State()
    waiting_for_nc_amount = State()


# ==================== Main Admin Menu ====================

@router.message(Command("start"), AdminFilter())
async def admin_start(message: Message, state: FSMContext):
    """Handle /start command in private chat for admins."""
    await state.clear()
    await message.answer(
        "👋 Добро пожаловать в админ-панель Nokta Bot!\n\n"
        "Выберите раздел:",
        reply_markup=admin_menu()
    )


@router.message(Command("admin"), AdminFilter())
async def admin_command(message: Message, state: FSMContext):
    """Handle /admin command to open admin panel."""
    await state.clear()
    await message.answer(
        "🛠 Админ-панель Nokta Bot\n\n"
        "Выберите раздел:",
        reply_markup=admin_menu()
    )


@router.callback_query(F.data == "admin:menu", AdminFilter())
async def admin_menu_callback(callback: CallbackQuery, state: FSMContext):
    """Handle admin menu callback."""
    await state.clear()
    await callback.message.edit_text(
        "🛠 Админ-панель Nokta Bot\n\n"
        "Выберите раздел:",
        reply_markup=admin_menu()
    )
    await callback.answer()


# ==================== Statistics Menu ====================

@router.callback_query(F.data == "admin:stats", AdminFilter())
async def stats_menu_callback(callback: CallbackQuery):
    """Handle statistics menu callback."""
    await callback.message.edit_text(
        "📊 Статистика чата\n\n"
        "Выберите период или категорию:",
        reply_markup=stats_menu()
    )
    await callback.answer()


@router.callback_query(F.data.startswith("stats:"), AdminFilter())
async def stats_action_callback(callback: CallbackQuery):
    """Handle statistics action callbacks."""
    action = callback.data.split(":")[1]
    
    async with async_session() as session:
        stats_service = StatsService(session)
        
        if action in ("today", "week", "month"):
            # Get message stats for period
            stats = await stats_service.get_message_stats(action)
            period_names = {"today": "сегодня", "week": "за неделю", "month": "за месяц"}
            
            text = (
                f"📊 Статистика {period_names[action]}\n\n"
                f"📝 Всего сообщений: {stats.total_messages}\n"
                f"🤬 С матом: {stats.messages_with_profanity}\n"
                f"⚔️ Конфликтных: {stats.messages_with_conflict}\n"
                f"👥 Уникальных пользователей: {stats.unique_users}"
            )
            
        elif action == "profanity":
            # Get profanity leaderboard
            leaderboard = await stats_service.get_profanity_leaderboard(limit=10)
            
            if not leaderboard:
                text = "🏆 Топ по мату\n\nПока нет данных"
            else:
                lines = ["🏆 Топ по мату (всё время)\n"]
                for i, entry in enumerate(leaderboard, 1):
                    name = entry.first_name
                    if entry.username:
                        name += f" (@{entry.username})"
                    lines.append(f"{i}. {name}: {entry.count}")
                text = "\n".join(lines)
                
        elif action == "conflicts":
            # Get conflict leaderboard
            leaderboard = await stats_service.get_conflict_leaderboard(limit=10)
            
            if not leaderboard:
                text = "⚔️ Топ по срачам\n\nПока нет данных"
            else:
                lines = ["⚔️ Топ по срачам (всё время)\n"]
                for i, entry in enumerate(leaderboard, 1):
                    name = entry.first_name
                    if entry.username:
                        name += f" (@{entry.username})"
                    lines.append(f"{i}. {name}: {entry.count}")
                text = "\n".join(lines)
                
        elif action == "worst":
            # Get worst messages
            worst = await stats_service.get_worst_messages(limit=10)
            
            if not worst:
                text = "💀 Худшие сообщения\n\nПока нет данных"
            else:
                lines = ["💀 Худшие сообщения\n"]
                for i, msg in enumerate(worst, 1):
                    name = msg.first_name
                    # Truncate long messages
                    msg_text = msg.text[:50] + "..." if len(msg.text) > 50 else msg.text
                    lines.append(f"{i}. {name} (⚠️{msg.profanity_severity}): {msg_text}")
                text = "\n".join(lines)
        else:
            text = "Неизвестное действие"
    
    await callback.message.edit_text(text, reply_markup=back_to_admin())
    await callback.answer()


# ==================== Moderation Menu ====================

@router.callback_query(F.data == "admin:mod", AdminFilter())
async def moderation_menu_callback(callback: CallbackQuery):
    """Handle moderation menu callback."""
    await callback.message.edit_text(
        "🛡 Модерация\n\n"
        "Выберите категорию:",
        reply_markup=moderation_menu()
    )
    await callback.answer()


@router.callback_query(F.data == "mod:bans", AdminFilter())
async def bans_list_callback(callback: CallbackQuery):
    """Handle banned users list callback."""
    async with async_session() as session:
        mod_service = ModerationService(session)
        bans = await mod_service.get_active_bans()
        
        if not bans:
            await callback.message.edit_text(
                "🚫 Забаненные пользователи\n\n"
                "Список пуст",
                reply_markup=back_to_admin()
            )
        else:
            await callback.message.edit_text(
                f"🚫 Забаненные пользователи ({len(bans)})\n\n"
                "Выберите пользователя для управления:",
                reply_markup=users_list(bans, "mod:ban", id_attr="user_id")
            )
    await callback.answer()


@router.callback_query(F.data.startswith("mod:ban:user:"), AdminFilter())
async def ban_user_detail_callback(callback: CallbackQuery):
    """Handle banned user detail callback."""
    user_id = int(callback.data.split(":")[3])
    
    async with async_session() as session:
        mod_service = ModerationService(session)
        ban = await mod_service.get_ban(user_id)
        
        if not ban:
            await callback.message.edit_text(
                "Пользователь не найден в списке забаненных",
                reply_markup=back_to_admin()
            )
        else:
            expires_text = "Навсегда" if ban.expires_at is None else ban.expires_at.strftime("%d.%m.%Y %H:%M")
            reason_text = ban.reason or "Не указана"
            
            await callback.message.edit_text(
                f"🚫 Забаненный пользователь\n\n"
                f"ID: {ban.user_id}\n"
                f"Причина: {reason_text}\n"
                f"Истекает: {expires_text}\n"
                f"Забанен: {ban.created_at.strftime('%d.%m.%Y %H:%M')}",
                reply_markup=ban_user_actions(user_id)
            )
    await callback.answer()


@router.callback_query(F.data.startswith("mod:ban:page:"), AdminFilter())
async def bans_page_callback(callback: CallbackQuery):
    """Handle bans list pagination."""
    page = int(callback.data.split(":")[3])
    
    async with async_session() as session:
        mod_service = ModerationService(session)
        bans = await mod_service.get_active_bans()
        
        await callback.message.edit_text(
            f"🚫 Забаненные пользователи ({len(bans)})\n\n"
            "Выберите пользователя для управления:",
            reply_markup=users_list(bans, "mod:ban", page=page, id_attr="user_id")
        )
    await callback.answer()


@router.callback_query(F.data.startswith("mod:unban:"), AdminFilter())
async def unban_user_callback(callback: CallbackQuery):
    """Handle unban user callback."""
    user_id = int(callback.data.split(":")[2])
    
    async with async_session() as session:
        mod_service = ModerationService(session)
        success = await mod_service.unban_user(user_id)
        
        if success:
            # Also unban in Telegram
            try:
                await callback.bot.unban_chat_member(settings.CHAT_ID, user_id, only_if_banned=True)
            except Exception:
                pass  # User might not be in chat
            
            await callback.message.edit_text(
                f"✅ Пользователь {user_id} разбанен",
                reply_markup=back_to_admin()
            )
        else:
            await callback.message.edit_text(
                "❌ Не удалось разбанить пользователя",
                reply_markup=back_to_admin()
            )
    await callback.answer()


@router.callback_query(F.data == "mod:mutes", AdminFilter())
async def mutes_list_callback(callback: CallbackQuery):
    """Handle muted users list callback."""
    async with async_session() as session:
        mod_service = ModerationService(session)
        mutes = await mod_service.get_active_mutes()
        
        if not mutes:
            await callback.message.edit_text(
                "🔇 Замученные пользователи\n\n"
                "Список пуст",
                reply_markup=back_to_admin()
            )
        else:
            await callback.message.edit_text(
                f"🔇 Замученные пользователи ({len(mutes)})\n\n"
                "Выберите пользователя для управления:",
                reply_markup=users_list(mutes, "mod:mute", id_attr="user_id")
            )
    await callback.answer()


@router.callback_query(F.data.startswith("mod:mute:user:"), AdminFilter())
async def mute_user_detail_callback(callback: CallbackQuery):
    """Handle muted user detail callback."""
    user_id = int(callback.data.split(":")[3])
    
    async with async_session() as session:
        mod_service = ModerationService(session)
        mute = await mod_service.get_mute(user_id)
        
        if not mute:
            await callback.message.edit_text(
                "Пользователь не найден в списке замученных",
                reply_markup=back_to_admin()
            )
        else:
            from datetime import datetime
            remaining = mute.expires_at - datetime.utcnow()
            remaining_mins = int(remaining.total_seconds() / 60)
            
            await callback.message.edit_text(
                f"🔇 Замученный пользователь\n\n"
                f"ID: {mute.user_id}\n"
                f"Истекает: {mute.expires_at.strftime('%d.%m.%Y %H:%M')}\n"
                f"Осталось: {remaining_mins} мин.\n"
                f"Замучен: {mute.created_at.strftime('%d.%m.%Y %H:%M')}",
                reply_markup=mute_user_actions(user_id)
            )
    await callback.answer()


@router.callback_query(F.data.startswith("mod:mute:page:"), AdminFilter())
async def mutes_page_callback(callback: CallbackQuery):
    """Handle mutes list pagination."""
    page = int(callback.data.split(":")[3])
    
    async with async_session() as session:
        mod_service = ModerationService(session)
        mutes = await mod_service.get_active_mutes()
        
        await callback.message.edit_text(
            f"🔇 Замученные пользователи ({len(mutes)})\n\n"
            "Выберите пользователя для управления:",
            reply_markup=users_list(mutes, "mod:mute", page=page, id_attr="user_id")
        )
    await callback.answer()


@router.callback_query(F.data.startswith("mod:unmute:"), AdminFilter())
async def unmute_user_callback(callback: CallbackQuery):
    """Handle unmute user callback."""
    user_id = int(callback.data.split(":")[2])
    
    async with async_session() as session:
        mod_service = ModerationService(session)
        success = await mod_service.unmute_user(user_id)
        
        if success:
            # Also unmute in Telegram
            try:
                from aiogram.types import ChatPermissions
                await callback.bot.restrict_chat_member(
                    settings.CHAT_ID,
                    user_id,
                    permissions=ChatPermissions(
                        can_send_messages=True,
                        can_send_media_messages=True,
                        can_send_other_messages=True,
                        can_add_web_page_previews=True
                    )
                )
            except Exception:
                pass
            
            await callback.message.edit_text(
                f"✅ Пользователь {user_id} размучен",
                reply_markup=back_to_admin()
            )
        else:
            await callback.message.edit_text(
                "❌ Не удалось размутить пользователя",
                reply_markup=back_to_admin()
            )
    await callback.answer()


# ==================== Promocodes Menu ====================

@router.callback_query(F.data == "admin:promo", AdminFilter())
async def promocodes_menu_callback(callback: CallbackQuery):
    """Handle promocodes menu callback."""
    await callback.message.edit_text(
        "🎫 Промокоды\n\n"
        "Выберите действие:",
        reply_markup=promocode_menu()
    )
    await callback.answer()


@router.callback_query(F.data == "promo:list", AdminFilter())
async def promocodes_list_callback(callback: CallbackQuery):
    """Handle promocodes list callback."""
    async with async_session() as session:
        game_service = GameService(session)
        promocodes = await game_service.get_all_promocodes()
        
        if not promocodes:
            await callback.message.edit_text(
                "🎫 Промокоды\n\n"
                "Список пуст",
                reply_markup=back_to_admin()
            )
        else:
            await callback.message.edit_text(
                f"🎫 Промокоды ({len(promocodes)})\n\n"
                "Выберите промокод для управления:",
                reply_markup=promocode_list(promocodes)
            )
    await callback.answer()


@router.callback_query(F.data.startswith("promo:page:"), AdminFilter())
async def promocodes_page_callback(callback: CallbackQuery):
    """Handle promocodes list pagination."""
    page = int(callback.data.split(":")[2])
    
    async with async_session() as session:
        game_service = GameService(session)
        promocodes = await game_service.get_all_promocodes()
        
        await callback.message.edit_text(
            f"🎫 Промокоды ({len(promocodes)})\n\n"
            "Выберите промокод для управления:",
            reply_markup=promocode_list(promocodes, page=page)
        )
    await callback.answer()


@router.callback_query(F.data.startswith("promo:view:"), AdminFilter())
async def promocode_detail_callback(callback: CallbackQuery):
    """Handle promocode detail callback."""
    promo_id = int(callback.data.split(":")[2])
    
    async with async_session() as session:
        game_service = GameService(session)
        promocodes = await game_service.get_all_promocodes()
        promo = next((p for p in promocodes if p.id == promo_id), None)
        
        if not promo:
            await callback.message.edit_text(
                "Промокод не найден",
                reply_markup=back_to_admin()
            )
        else:
            uses_text = f"{promo.current_uses}"
            if promo.max_uses:
                uses_text += f"/{promo.max_uses}"
            else:
                uses_text += " (безлимит)"
            
            await callback.message.edit_text(
                f"🎫 Промокод: {promo.code}\n\n"
                f"💰 Награда: {promo.nc_amount} NC\n"
                f"📊 Использований: {uses_text}\n"
                f"📅 Создан: {promo.created_at.strftime('%d.%m.%Y %H:%M')}",
                reply_markup=promocode_actions(promo.id, promo.code)
            )
    await callback.answer()


@router.callback_query(F.data.startswith("promo:delete:"), AdminFilter())
async def promocode_delete_callback(callback: CallbackQuery):
    """Handle promocode delete callback."""
    code = callback.data.split(":")[2]
    
    async with async_session() as session:
        game_service = GameService(session)
        success = await game_service.delete_promocode(code)
        
        if success:
            await callback.message.edit_text(
                f"✅ Промокод {code} удалён",
                reply_markup=back_to_admin()
            )
        else:
            await callback.message.edit_text(
                "❌ Не удалось удалить промокод",
                reply_markup=back_to_admin()
            )
    await callback.answer()


@router.callback_query(F.data == "promo:create", AdminFilter())
async def promocode_create_callback(callback: CallbackQuery, state: FSMContext):
    """Handle promocode create callback."""
    await state.set_state(AdminStates.waiting_for_promocode_code)
    await callback.message.edit_text(
        "🎫 Создание промокода\n\n"
        "Введите код промокода (латиница, цифры):",
        reply_markup=back_to_admin()
    )
    await callback.answer()


@router.message(StateFilter(AdminStates.waiting_for_promocode_code), AdminFilter())
async def promocode_code_handler(message: Message, state: FSMContext):
    """Handle promocode code input."""
    code = message.text.strip().upper()
    
    if not code.isalnum():
        await message.answer(
            "❌ Код должен содержать только латиницу и цифры.\n"
            "Попробуйте ещё раз:",
            reply_markup=back_to_admin()
        )
        return
    
    await state.update_data(promo_code=code)
    await state.set_state(AdminStates.waiting_for_promocode_amount)
    await message.answer(
        f"Код: {code}\n\n"
        "Введите количество NC для награды:",
        reply_markup=back_to_admin()
    )


@router.message(StateFilter(AdminStates.waiting_for_promocode_amount), AdminFilter())
async def promocode_amount_handler(message: Message, state: FSMContext):
    """Handle promocode amount input."""
    try:
        amount = int(message.text.strip())
        if amount <= 0:
            raise ValueError()
    except ValueError:
        await message.answer(
            "❌ Введите положительное число.\n"
            "Попробуйте ещё раз:",
            reply_markup=back_to_admin()
        )
        return
    
    await state.update_data(promo_amount=amount)
    await state.set_state(AdminStates.waiting_for_promocode_max_uses)
    await message.answer(
        f"Награда: {amount} NC\n\n"
        "Введите максимальное количество использований\n"
        "(или 0 для безлимита):",
        reply_markup=back_to_admin()
    )


@router.message(StateFilter(AdminStates.waiting_for_promocode_max_uses), AdminFilter())
async def promocode_max_uses_handler(message: Message, state: FSMContext):
    """Handle promocode max uses input."""
    try:
        max_uses = int(message.text.strip())
        if max_uses < 0:
            raise ValueError()
    except ValueError:
        await message.answer(
            "❌ Введите неотрицательное число.\n"
            "Попробуйте ещё раз:",
            reply_markup=back_to_admin()
        )
        return
    
    data = await state.get_data()
    code = data["promo_code"]
    amount = data["promo_amount"]
    max_uses = max_uses if max_uses > 0 else None
    
    async with async_session() as session:
        game_service = GameService(session)
        try:
            await game_service.create_promocode(
                code=code,
                amount=amount,
                max_uses=max_uses,
                created_by=message.from_user.id
            )
            
            uses_text = str(max_uses) if max_uses else "безлимит"
            await message.answer(
                f"✅ Промокод создан!\n\n"
                f"🎫 Код: {code}\n"
                f"💰 Награда: {amount} NC\n"
                f"📊 Лимит: {uses_text}",
                reply_markup=back_to_admin()
            )
        except ValueError as e:
            await message.answer(
                f"❌ Ошибка: {str(e)}",
                reply_markup=back_to_admin()
            )
    
    await state.clear()


# ==================== Giveaways Menu ====================

@router.callback_query(F.data == "admin:giveaway", AdminFilter())
async def giveaways_menu_callback(callback: CallbackQuery):
    """Handle giveaways menu callback."""
    await callback.message.edit_text(
        "🎁 Розыгрыши\n\n"
        "Выберите действие:",
        reply_markup=giveaway_menu()
    )
    await callback.answer()


@router.callback_query(F.data == "giveaway:active", AdminFilter())
async def giveaways_active_callback(callback: CallbackQuery):
    """Handle active giveaways list callback."""
    async with async_session() as session:
        giveaway_service = GiveawayService(session)
        giveaways = await giveaway_service.get_active_giveaways()
        
        if not giveaways:
            await callback.message.edit_text(
                "📋 Активные розыгрыши\n\n"
                "Список пуст",
                reply_markup=back_to_admin()
            )
        else:
            await callback.message.edit_text(
                f"📋 Активные розыгрыши ({len(giveaways)})\n\n"
                "Выберите розыгрыш для управления:",
                reply_markup=giveaway_list(giveaways, is_active=True)
            )
    await callback.answer()


@router.callback_query(F.data == "giveaway:history", AdminFilter())
async def giveaways_history_callback(callback: CallbackQuery):
    """Handle past giveaways list callback."""
    async with async_session() as session:
        giveaway_service = GiveawayService(session)
        giveaways = await giveaway_service.get_past_giveaways(limit=20)
        
        if not giveaways:
            await callback.message.edit_text(
                "📜 История розыгрышей\n\n"
                "Список пуст",
                reply_markup=back_to_admin()
            )
        else:
            await callback.message.edit_text(
                f"📜 История розыгрышей ({len(giveaways)})\n\n"
                "Выберите розыгрыш для просмотра:",
                reply_markup=giveaway_list(giveaways, is_active=False)
            )
    await callback.answer()


@router.callback_query(F.data.startswith("giveaway:view:"), AdminFilter())
async def giveaway_detail_callback(callback: CallbackQuery):
    """Handle giveaway detail callback."""
    giveaway_id = int(callback.data.split(":")[2])
    
    async with async_session() as session:
        giveaway_service = GiveawayService(session)
        giveaway = await giveaway_service.get_giveaway(giveaway_id)
        
        if not giveaway:
            await callback.message.edit_text(
                "Розыгрыш не найден",
                reply_markup=back_to_admin()
            )
        else:
            participant_count = await giveaway_service.get_participant_count(giveaway_id)
            
            if giveaway.prize_type == "nc":
                prize = f"{giveaway.prize_amount} NC"
            else:
                prize = giveaway.prize_description or "Приз"
            
            status_map = {"active": "🟢 Активен", "completed": "✅ Завершён", "cancelled": "❌ Отменён"}
            status = status_map.get(giveaway.status, giveaway.status)
            
            text = (
                f"🎁 Розыгрыш #{giveaway.id}\n\n"
                f"🎯 Приз: {prize}\n"
                f"👥 Победителей: {giveaway.winner_count}\n"
                f"📊 Участников: {participant_count}\n"
                f"📅 Завершение: {giveaway.ends_at.strftime('%d.%m.%Y %H:%M')}\n"
                f"📌 Статус: {status}"
            )
            
            # Show winners if completed
            if giveaway.status == "completed":
                winners = await giveaway_service.get_winners(giveaway_id)
                if winners:
                    text += f"\n\n🏆 Победители: {len(winners)}"
            
            await callback.message.edit_text(
                text,
                reply_markup=giveaway_actions(giveaway_id, giveaway.status == "active")
            )
    await callback.answer()


@router.callback_query(F.data.startswith("giveaway:draw:"), AdminFilter())
async def giveaway_draw_callback(callback: CallbackQuery):
    """Handle early giveaway draw callback - show distribution options if multiple winners."""
    giveaway_id = int(callback.data.split(":")[2])
    
    async with async_session() as session:
        giveaway_service = GiveawayService(session)
        giveaway = await giveaway_service.get_giveaway(giveaway_id)
        
        if not giveaway:
            await callback.message.edit_text(
                "❌ Розыгрыш не найден",
                reply_markup=back_to_admin()
            )
            await callback.answer()
            return
        
        participant_count = await giveaway_service.get_participant_count(giveaway_id)
        
        # If NC prize with multiple winners, show distribution options
        if giveaway.prize_type == "nc" and giveaway.winner_count > 1 and participant_count > 1:
            from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
            
            await callback.message.edit_text(
                f"🎁 Завершение розыгрыша #{giveaway_id}\n\n"
                f"🎯 Приз: {giveaway.prize_amount} NC\n"
                f"👥 Победителей: {min(giveaway.winner_count, participant_count)}\n\n"
                f"Выберите способ распределения призов:",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(
                        text="⚖️ Поровну",
                        callback_data=f"giveaway:finish:{giveaway_id}:equal"
                    )],
                    [InlineKeyboardButton(
                        text="🏆 По местам (1й > 2й > 3й)",
                        callback_data=f"giveaway:finish:{giveaway_id}:places"
                    )],
                    [InlineKeyboardButton(text="❌ Отмена", callback_data=f"giveaway:view:{giveaway_id}")]
                ])
            )
        else:
            # Single winner or custom prize - proceed directly
            await _finish_giveaway(callback, giveaway_id, "equal")
    
    await callback.answer()


@router.callback_query(F.data.startswith("giveaway:finish:"), AdminFilter())
async def giveaway_finish_callback(callback: CallbackQuery):
    """Handle giveaway finish with distribution mode."""
    parts = callback.data.split(":")
    giveaway_id = int(parts[2])
    distribution_mode = parts[3] if len(parts) > 3 else "equal"
    
    await _finish_giveaway(callback, giveaway_id, distribution_mode)
    await callback.answer()


async def _finish_giveaway(callback: CallbackQuery, giveaway_id: int, distribution_mode: str):
    """Finish giveaway and announce winners."""
    import json
    from bot.models.user import User
    
    async with async_session() as session:
        giveaway_service = GiveawayService(session)
        game_service = GameService(session)
        
        try:
            # Get giveaway info before drawing winners (to get message_id)
            giveaway = await giveaway_service.get_giveaway(giveaway_id)
            if not giveaway:
                await callback.message.edit_text(
                    "❌ Розыгрыш не найден",
                    reply_markup=back_to_admin()
                )
                return
            
            original_message_id = giveaway.message_id
            
            # Use saved distribution mode if not overridden
            mode = distribution_mode or giveaway.distribution_mode or "equal"
            
            winners = await giveaway_service.draw_winners(giveaway_id, game_service, mode)
            
            # Unpin and delete original giveaway message in chat
            try:
                await callback.bot.unpin_chat_message(settings.CHAT_ID, original_message_id)
            except Exception as e:
                logger.warning(f"Could not unpin giveaway message: {e}")
            
            try:
                await callback.bot.delete_message(settings.CHAT_ID, original_message_id)
            except Exception as e:
                logger.warning(f"Could not delete giveaway message: {e}")
            
            if not winners:
                await callback.message.edit_text(
                    "✅ Розыгрыш завершён\n\n"
                    "Участников не было, победители не определены.",
                    reply_markup=back_to_admin()
                )
            else:
                # Refresh giveaway data
                giveaway = await giveaway_service.get_giveaway(giveaway_id)
                
                # Get winner usernames from database
                winner_users = {}
                for user_id in winners:
                    result = await session.execute(
                        select(User).where(User.id == user_id)
                    )
                    user = result.scalar_one_or_none()
                    if user:
                        if user.username:
                            winner_users[user_id] = f"@{user.username}"
                        else:
                            winner_users[user_id] = user.first_name or f"User {user_id}"
                    else:
                        winner_users[user_id] = f"User {user_id}"
                
                # Parse custom prizes for custom prize type
                custom_prizes = None
                if giveaway.custom_prizes:
                    try:
                        custom_prizes = json.loads(giveaway.custom_prizes)
                    except:
                        pass
                
                # Build winner announcement
                winner_lines = []
                if giveaway.prize_type == "nc":
                    # Get prize distribution
                    prize_info = await giveaway_service.get_winner_prizes(giveaway_id, mode)
                    for i, (user_id, amount) in enumerate(prize_info, 1):
                        place_emoji = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else f"{i}."
                        username = winner_users.get(user_id, f"User {user_id}")
                        winner_lines.append(f"{place_emoji} {username} — {amount} NC")
                    prize_text = f"{giveaway.prize_amount} NC"
                else:
                    # Custom prizes
                    for i, user_id in enumerate(winners, 1):
                        place_emoji = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else f"{i}."
                        username = winner_users.get(user_id, f"User {user_id}")
                        if custom_prizes and i <= len(custom_prizes):
                            prize = custom_prizes[i-1]
                            winner_lines.append(f"{place_emoji} {username} — {prize}")
                        else:
                            winner_lines.append(f"{place_emoji} {username}")
                    prize_text = giveaway.prize_description or "Приз"
                
                announcement = (
                    f"🎉 <b>Розыгрыш завершён!</b>\n\n"
                    f"🎯 Приз: {prize_text}\n\n"
                    f"🏆 <b>Победители:</b>\n" + "\n".join(winner_lines)
                )
                
                # Use admin-only close button
                from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
                admin_close_kb = InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="❌ Закрыть", callback_data="giveaway:close_announce")]
                ])
                
                try:
                    await callback.bot.send_message(
                        settings.CHAT_ID,
                        announcement,
                        reply_markup=admin_close_kb
                    )
                except Exception as e:
                    logger.error(f"Error sending giveaway announcement: {e}")
                
                await callback.message.edit_text(
                    f"✅ Розыгрыш завершён!\n\n"
                    f"🏆 Победителей: {len(winners)}",
                    reply_markup=back_to_admin()
                )
        except ValueError as e:
            await callback.message.edit_text(
                f"❌ Ошибка: {str(e)}",
                reply_markup=back_to_admin()
            )


@router.callback_query(F.data.startswith("giveaway:cancel:"), AdminFilter())
async def giveaway_cancel_callback(callback: CallbackQuery):
    """Handle giveaway cancel callback."""
    giveaway_id = int(callback.data.split(":")[2])
    
    async with async_session() as session:
        giveaway_service = GiveawayService(session)
        
        # Get giveaway to get message_id before canceling
        giveaway = await giveaway_service.get_giveaway(giveaway_id)
        if giveaway:
            original_message_id = giveaway.message_id
            
            success = await giveaway_service.cancel_giveaway(giveaway_id)
            
            if success:
                # Unpin and delete original giveaway message in chat
                try:
                    await callback.bot.unpin_chat_message(settings.CHAT_ID, original_message_id)
                except Exception as e:
                    logger.warning(f"Could not unpin giveaway message: {e}")
                
                try:
                    await callback.bot.delete_message(settings.CHAT_ID, original_message_id)
                except Exception as e:
                    logger.warning(f"Could not delete giveaway message: {e}")
                
                await callback.message.edit_text(
                    "✅ Розыгрыш отменён",
                    reply_markup=back_to_admin()
                )
            else:
                await callback.message.edit_text(
                    "❌ Не удалось отменить розыгрыш",
                    reply_markup=back_to_admin()
                )
        else:
            await callback.message.edit_text(
                "❌ Розыгрыш не найден",
                reply_markup=back_to_admin()
            )
    await callback.answer()


@router.callback_query(F.data == "giveaway:create", AdminFilter())
async def giveaway_create_callback(callback: CallbackQuery, state: FSMContext):
    """Handle giveaway create callback."""
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    
    await state.set_state(AdminStates.waiting_for_giveaway_prize_type)
    await callback.message.edit_text(
        "🎁 Создание розыгрыша\n\n"
        "Выберите тип приза:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="💰 NC (Nokta Credits)", callback_data="giveaway:type:nc")],
            [InlineKeyboardButton(text="🎯 Другой приз", callback_data="giveaway:type:custom")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="admin:giveaway")]
        ])
    )
    await callback.answer()


@router.callback_query(F.data.startswith("giveaway:type:"), StateFilter(AdminStates.waiting_for_giveaway_prize_type), AdminFilter())
async def giveaway_type_callback(callback: CallbackQuery, state: FSMContext):
    """Handle giveaway prize type selection."""
    prize_type = callback.data.split(":")[2]
    await state.update_data(prize_type=prize_type)
    
    if prize_type == "nc":
        await state.set_state(AdminStates.waiting_for_giveaway_prize_amount)
        await callback.message.edit_text(
            "💰 Введите количество NC для приза:",
            reply_markup=back_to_admin()
        )
    else:
        await state.set_state(AdminStates.waiting_for_giveaway_prize_description)
        await callback.message.edit_text(
            "🎯 Введите описание приза:",
            reply_markup=back_to_admin()
        )
    await callback.answer()


@router.message(StateFilter(AdminStates.waiting_for_giveaway_prize_amount), AdminFilter())
async def giveaway_prize_amount_handler(message: Message, state: FSMContext):
    """Handle giveaway prize amount input."""
    try:
        amount = int(message.text.strip())
        if amount <= 0:
            raise ValueError()
    except ValueError:
        await message.answer(
            "❌ Введите положительное число.\n"
            "Попробуйте ещё раз:",
            reply_markup=back_to_admin()
        )
        return
    
    await state.update_data(prize_amount=amount, prize_description=None)
    await state.set_state(AdminStates.waiting_for_giveaway_winner_count)
    await message.answer(
        f"Приз: {amount} NC\n\n"
        "Введите количество победителей:",
        reply_markup=back_to_admin()
    )


@router.message(StateFilter(AdminStates.waiting_for_giveaway_prize_description), AdminFilter())
async def giveaway_prize_description_handler(message: Message, state: FSMContext):
    """Handle giveaway prize description input."""
    description = message.text.strip()
    
    if len(description) < 3:
        await message.answer(
            "❌ Описание слишком короткое.\n"
            "Попробуйте ещё раз:",
            reply_markup=back_to_admin()
        )
        return
    
    await state.update_data(prize_description=description, prize_amount=None)
    await state.set_state(AdminStates.waiting_for_giveaway_winner_count)
    await message.answer(
        f"Приз: {description}\n\n"
        "Введите количество победителей:",
        reply_markup=back_to_admin()
    )


@router.message(StateFilter(AdminStates.waiting_for_giveaway_winner_count), AdminFilter())
async def giveaway_winner_count_handler(message: Message, state: FSMContext):
    """Handle giveaway winner count input."""
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    
    try:
        count = int(message.text.strip())
        if count <= 0:
            raise ValueError()
    except ValueError:
        await message.answer(
            "❌ Введите положительное число.\n"
            "Попробуйте ещё раз:",
            reply_markup=back_to_admin()
        )
        return
    
    await state.update_data(winner_count=count)
    data = await state.get_data()
    prize_type = data.get("prize_type")
    prize_amount = data.get("prize_amount")
    
    # If only 1 winner, skip distribution selection
    if count == 1:
        await state.update_data(distribution_mode="equal", custom_prizes=None)
        await state.set_state(AdminStates.waiting_for_giveaway_duration)
        await message.answer(
            f"Победителей: {count}\n\n"
            "Введите длительность розыгрыша в днях:",
            reply_markup=back_to_admin()
        )
        return
    
    # Multiple winners - show distribution options
    await state.set_state(AdminStates.waiting_for_giveaway_prize_distribution)
    
    if prize_type == "nc":
        # NC prize - show distribution modes
        per_winner = prize_amount // count
        
        # Calculate "places" distribution preview
        if count == 2:
            places_preview = f"1й: {int(prize_amount * 0.6)} NC, 2й: {int(prize_amount * 0.4)} NC"
        elif count == 3:
            places_preview = f"1й: {int(prize_amount * 0.5)} NC, 2й: {int(prize_amount * 0.3)} NC, 3й: {int(prize_amount * 0.2)} NC"
        else:
            first = int(prize_amount * 0.4)
            other = (prize_amount - first) // (count - 1)
            places_preview = f"1й: {first} NC, остальным по {other} NC"
        
        await message.answer(
            f"Победителей: {count}\n"
            f"Общий приз: {prize_amount} NC\n\n"
            f"Выберите способ распределения:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(
                    text=f"⚖️ Всем поровну ({per_winner} NC каждому)",
                    callback_data="giveaway:dist:equal"
                )],
                [InlineKeyboardButton(
                    text=f"🏆 По местам",
                    callback_data="giveaway:dist:places"
                )],
                [InlineKeyboardButton(
                    text="✏️ Указать вручную",
                    callback_data="giveaway:dist:custom"
                )],
                [InlineKeyboardButton(text="❌ Отмена", callback_data="admin:giveaway")]
            ])
        )
    else:
        # Custom prize - need to specify prizes for each place
        await message.answer(
            f"Победителей: {count}\n\n"
            f"Выберите способ указания призов:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(
                    text="🎁 Один приз для всех",
                    callback_data="giveaway:dist:equal"
                )],
                [InlineKeyboardButton(
                    text="✏️ Разные призы для каждого места",
                    callback_data="giveaway:dist:custom"
                )],
                [InlineKeyboardButton(text="❌ Отмена", callback_data="admin:giveaway")]
            ])
        )


@router.callback_query(F.data.startswith("giveaway:dist:"), StateFilter(AdminStates.waiting_for_giveaway_prize_distribution), AdminFilter())
async def giveaway_distribution_callback(callback: CallbackQuery, state: FSMContext):
    """Handle prize distribution mode selection."""
    mode = callback.data.split(":")[2]
    data = await state.get_data()
    winner_count = data.get("winner_count", 1)
    prize_type = data.get("prize_type")
    prize_amount = data.get("prize_amount")
    prize_description = data.get("prize_description")
    
    if mode == "custom":
        # Custom distribution - need to enter prizes manually
        await state.update_data(distribution_mode="custom", custom_prizes=[], current_place=1)
        await state.set_state(AdminStates.waiting_for_giveaway_custom_prizes)
        
        if prize_type == "nc":
            await callback.message.edit_text(
                f"✏️ Ручное распределение NC\n\n"
                f"Общий приз: {prize_amount} NC\n"
                f"Победителей: {winner_count}\n\n"
                f"Введите приз для 1 места (NC):",
                reply_markup=back_to_admin()
            )
        else:
            await callback.message.edit_text(
                f"✏️ Указание призов для каждого места\n\n"
                f"Победителей: {winner_count}\n\n"
                f"Введите приз для 1 места:",
                reply_markup=back_to_admin()
            )
    else:
        # Equal or places distribution
        await state.update_data(distribution_mode=mode, custom_prizes=None)
        await state.set_state(AdminStates.waiting_for_giveaway_duration)
        
        if mode == "equal":
            if prize_type == "nc":
                per_winner = prize_amount // winner_count
                preview = f"Каждый получит: {per_winner} NC"
            else:
                preview = f"Приз: {prize_description}"
        else:  # places
            if prize_type == "nc":
                if winner_count == 2:
                    preview = f"1й: {int(prize_amount * 0.6)} NC, 2й: {int(prize_amount * 0.4)} NC"
                elif winner_count == 3:
                    preview = f"1й: {int(prize_amount * 0.5)} NC, 2й: {int(prize_amount * 0.3)} NC, 3й: {int(prize_amount * 0.2)} NC"
                else:
                    first = int(prize_amount * 0.4)
                    other = (prize_amount - first) // (winner_count - 1)
                    preview = f"1й: {first} NC, остальным по {other} NC"
            else:
                preview = f"Приз: {prize_description}"
        
        await callback.message.edit_text(
            f"Распределение: {preview}\n\n"
            "Введите длительность розыгрыша в днях:",
            reply_markup=back_to_admin()
        )
    
    await callback.answer()


@router.message(StateFilter(AdminStates.waiting_for_giveaway_custom_prizes), AdminFilter())
async def giveaway_custom_prize_handler(message: Message, state: FSMContext):
    """Handle custom prize input for each place."""
    data = await state.get_data()
    prize_type = data.get("prize_type")
    winner_count = data.get("winner_count", 1)
    current_place = data.get("current_place", 1)
    custom_prizes = data.get("custom_prizes", [])
    prize_amount = data.get("prize_amount", 0)
    
    if prize_type == "nc":
        # Parse NC amount
        try:
            amount = int(message.text.strip())
            if amount <= 0:
                raise ValueError()
        except ValueError:
            await message.answer(
                "❌ Введите положительное число.\n"
                f"Введите приз для {current_place} места (NC):",
                reply_markup=back_to_admin()
            )
            return
        
        custom_prizes.append(amount)
        
        # Check if we've collected all prizes
        if current_place >= winner_count:
            # Validate total doesn't exceed prize_amount
            total = sum(custom_prizes)
            if total > prize_amount:
                await message.answer(
                    f"❌ Сумма призов ({total} NC) превышает общий приз ({prize_amount} NC)!\n"
                    f"Начните заново или отмените.",
                    reply_markup=back_to_admin()
                )
                await state.update_data(custom_prizes=[], current_place=1)
                return
            
            # All prizes collected
            await state.update_data(custom_prizes=custom_prizes)
            await state.set_state(AdminStates.waiting_for_giveaway_duration)
            
            prizes_text = ", ".join([f"{i+1}й: {p} NC" for i, p in enumerate(custom_prizes)])
            await message.answer(
                f"✅ Распределение: {prizes_text}\n\n"
                "Введите длительность розыгрыша в днях:",
                reply_markup=back_to_admin()
            )
        else:
            # Ask for next place
            await state.update_data(custom_prizes=custom_prizes, current_place=current_place + 1)
            remaining = prize_amount - sum(custom_prizes)
            await message.answer(
                f"✅ {current_place} место: {amount} NC\n"
                f"Осталось: {remaining} NC\n\n"
                f"Введите приз для {current_place + 1} места (NC):",
                reply_markup=back_to_admin()
            )
    else:
        # Custom prize description
        prize_text = message.text.strip()
        if len(prize_text) < 2:
            await message.answer(
                "❌ Описание слишком короткое.\n"
                f"Введите приз для {current_place} места:",
                reply_markup=back_to_admin()
            )
            return
        
        custom_prizes.append(prize_text)
        
        if current_place >= winner_count:
            # All prizes collected
            await state.update_data(custom_prizes=custom_prizes)
            await state.set_state(AdminStates.waiting_for_giveaway_duration)
            
            prizes_text = "\n".join([f"{i+1} место: {p}" for i, p in enumerate(custom_prizes)])
            await message.answer(
                f"✅ Призы:\n{prizes_text}\n\n"
                "Введите длительность розыгрыша в днях:",
                reply_markup=back_to_admin()
            )
        else:
            await state.update_data(custom_prizes=custom_prizes, current_place=current_place + 1)
            await message.answer(
                f"✅ {current_place} место: {prize_text}\n\n"
                f"Введите приз для {current_place + 1} места:",
                reply_markup=back_to_admin()
            )


@router.message(StateFilter(AdminStates.waiting_for_giveaway_duration), AdminFilter())
async def giveaway_duration_handler(message: Message, state: FSMContext):
    """Handle giveaway duration input and create giveaway."""
    try:
        duration = int(message.text.strip())
        if duration <= 0:
            raise ValueError()
    except ValueError:
        await message.answer(
            "❌ Введите положительное число.\n"
            "Попробуйте ещё раз:",
            reply_markup=back_to_admin()
        )
        return
    
    data = await state.get_data()
    prize_type = data["prize_type"]
    prize_amount = data.get("prize_amount")
    prize_description = data.get("prize_description")
    winner_count = data["winner_count"]
    
    # Create announcement message first
    if prize_type == "nc":
        prize_text = f"{prize_amount} NC"
    else:
        prize_text = prize_description
    
    from bot.keyboards.inline import giveaway_participate
    
    announcement = (
        f"🎁 РОЗЫГРЫШ!\n\n"
        f"🎯 Приз: {prize_text}\n"
        f"👥 Победителей: {winner_count}\n"
        f"⏰ Длительность: {duration} дн.\n\n"
        f"Нажмите кнопку ниже, чтобы участвовать!"
    )
    
    try:
        # Send announcement to chat (we'll update with giveaway ID after creation)
        announcement_msg = await message.bot.send_message(
            settings.CHAT_ID,
            announcement,
            reply_markup=close_button()  # Temporary, will be updated
        )
        
        async with async_session() as session:
            giveaway_service = GiveawayService(session)
            
            # Get distribution settings
            distribution_mode = data.get("distribution_mode", "equal")
            custom_prizes = data.get("custom_prizes")
            
            giveaway = await giveaway_service.create_giveaway(
                prize_type=prize_type,
                prize_amount=prize_amount,
                prize_description=prize_description,
                winner_count=winner_count,
                duration_days=duration,
                created_by=message.from_user.id,
                message_id=announcement_msg.message_id,
                distribution_mode=distribution_mode,
                custom_prizes=custom_prizes
            )
            
            # Update announcement with participate button
            await announcement_msg.edit_reply_markup(
                reply_markup=giveaway_participate(giveaway.id)
            )
            
            # Pin the giveaway message
            try:
                await message.bot.pin_chat_message(
                    chat_id=settings.CHAT_ID,
                    message_id=announcement_msg.message_id,
                    disable_notification=True
                )
            except Exception as e:
                logger.warning(f"Could not pin giveaway message: {e}")
            
            await message.answer(
                f"✅ Розыгрыш создан и закреплён!\n\n"
                f"🎯 Приз: {prize_text}\n"
                f"👥 Победителей: {winner_count}\n"
                f"⏰ Длительность: {duration} дн.",
                reply_markup=back_to_admin()
            )
    except Exception as e:
        await message.answer(
            f"❌ Ошибка при создании розыгрыша: {str(e)}",
            reply_markup=back_to_admin()
        )
    
    await state.clear()


# ==================== Settings Menu ====================

@router.callback_query(F.data == "admin:settings", AdminFilter())
async def settings_menu_callback(callback: CallbackQuery):
    """Handle settings menu callback."""
    async with async_session() as session:
        settings_service = SettingsService(session)
        all_settings = await settings_service.get_all_settings()
        
        await callback.message.edit_text(
            "⚙️ <b>Настройки бота</b>\n\n"
            "Нажмите на функцию, чтобы включить/выключить:",
            reply_markup=settings_menu(all_settings)
        )
    await callback.answer()


@router.callback_query(F.data.startswith("settings:toggle:"), AdminFilter())
async def settings_toggle_callback(callback: CallbackQuery):
    """Handle settings toggle callback."""
    key = callback.data.split(":")[2]
    
    async with async_session() as session:
        settings_service = SettingsService(session)
        new_value = await settings_service.toggle_setting(key)
        
        if new_value is not None:
            status = "включена" if new_value else "выключена"
            await callback.answer(f"✅ Функция {status}")
            
            # Refresh settings menu
            all_settings = await settings_service.get_all_settings()
            await callback.message.edit_text(
                "⚙️ <b>Настройки бота</b>\n\n"
                "Нажмите на функцию, чтобы включить/выключить:",
                reply_markup=settings_menu(all_settings)
            )
        else:
            await callback.answer("❌ Настройка не найдена", show_alert=True)


# ==================== Give NC ====================

@router.callback_query(F.data == "admin:give_nc", AdminFilter())
async def give_nc_callback(callback: CallbackQuery, state: FSMContext):
    """Handle give NC callback."""
    await state.set_state(AdminStates.waiting_for_nc_user_id)
    await callback.message.edit_text(
        "💰 <b>Выдача Nokta Coins</b>\n\n"
        "Введите ID пользователя:\n"
        "<i>(можно переслать сообщение от пользователя)</i>",
        reply_markup=back_to_admin()
    )
    await callback.answer()


@router.message(StateFilter(AdminStates.waiting_for_nc_user_id), AdminFilter())
async def nc_user_id_handler(message: Message, state: FSMContext):
    """Handle NC user ID input."""
    # Check if it's a forwarded message
    if message.forward_from:
        user_id = message.forward_from.id
        user_name = message.forward_from.first_name
    else:
        try:
            user_id = int(message.text.strip())
            user_name = None
        except ValueError:
            await message.answer(
                "❌ Введите корректный ID пользователя (число).\n"
                "Или перешлите сообщение от пользователя.",
                reply_markup=back_to_admin()
            )
            return
    
    await state.update_data(nc_user_id=user_id, nc_user_name=user_name)
    await state.set_state(AdminStates.waiting_for_nc_amount)
    
    display_name = f"{user_name} (ID: {user_id})" if user_name else f"ID: {user_id}"
    await message.answer(
        f"💰 <b>Выдача NC</b>\n\n"
        f"Получатель: {display_name}\n\n"
        f"Введите количество NC для выдачи:",
        reply_markup=back_to_admin()
    )


@router.message(StateFilter(AdminStates.waiting_for_nc_amount), AdminFilter())
async def nc_amount_handler(message: Message, state: FSMContext):
    """Handle NC amount input and give NC."""
    try:
        amount = int(message.text.strip())
        if amount <= 0:
            raise ValueError()
    except ValueError:
        await message.answer(
            "❌ Введите положительное число.\n"
            "Попробуйте ещё раз:",
            reply_markup=back_to_admin()
        )
        return
    
    data = await state.get_data()
    user_id = data["nc_user_id"]
    user_name = data.get("nc_user_name")
    
    async with async_session() as session:
        game_service = GameService(session)
        
        try:
            new_balance = await game_service.add_nc(user_id, amount)
            
            display_name = f"{user_name} (ID: {user_id})" if user_name else f"ID: {user_id}"
            await message.answer(
                f"✅ <b>NC выданы!</b>\n\n"
                f"👤 Получатель: {display_name}\n"
                f"💰 Выдано: <b>{amount}</b> NC\n"
                f"💳 Новый баланс: <b>{new_balance}</b> NC",
                reply_markup=back_to_admin()
            )
        except Exception as e:
            logger.error(f"Error giving NC: {e}")
            await message.answer(
                f"❌ Ошибка при выдаче NC: {str(e)}",
                reply_markup=back_to_admin()
            )
    
    await state.clear()


# ==================== Moderator Management (Task 15.3) ====================

@router.callback_query(F.data == "mod:moderators", AdminFilter())
async def moderators_list_callback(callback: CallbackQuery):
    """Handle moderators list callback."""
    async with async_session() as session:
        mod_service = ModerationService(session)
        moderators = await mod_service.get_moderators()
        
        if not moderators:
            await callback.message.edit_text(
                "👮 Модераторы\n\n"
                "Список пуст",
                reply_markup=add_moderator_button()
            )
        else:
            # Create keyboard with moderators and add button
            from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
            
            buttons = []
            for mod in moderators:
                buttons.append([InlineKeyboardButton(
                    text=f"👮 ID: {mod.user_id}",
                    callback_data=f"mod:moderator:user:{mod.user_id}"
                )])
            
            buttons.append([InlineKeyboardButton(text="➕ Добавить модератора", callback_data="mod:add_moderator")])
            buttons.append([InlineKeyboardButton(text="◀️ Назад", callback_data="admin:mod")])
            buttons.append([InlineKeyboardButton(text="❌ Закрыть", callback_data="close")])
            
            await callback.message.edit_text(
                f"👮 Модераторы ({len(moderators)})\n\n"
                "Выберите модератора для управления:",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)
            )
    await callback.answer()


@router.callback_query(F.data.startswith("mod:moderator:user:"), AdminFilter())
async def moderator_detail_callback(callback: CallbackQuery):
    """Handle moderator detail callback."""
    user_id = int(callback.data.split(":")[3])
    
    async with async_session() as session:
        mod_service = ModerationService(session)
        is_mod = await mod_service.is_moderator(user_id)
        
        if not is_mod:
            await callback.message.edit_text(
                "Пользователь не является модератором",
                reply_markup=back_to_admin()
            )
        else:
            # Try to get user info from Telegram
            try:
                chat_member = await callback.bot.get_chat_member(settings.CHAT_ID, user_id)
                user_info = chat_member.user
                name = user_info.first_name
                if user_info.username:
                    name += f" (@{user_info.username})"
            except Exception:
                name = f"ID: {user_id}"
            
            await callback.message.edit_text(
                f"👮 Модератор\n\n"
                f"👤 {name}\n"
                f"🆔 ID: {user_id}",
                reply_markup=moderator_actions(user_id)
            )
    await callback.answer()


@router.callback_query(F.data.startswith("mod:remove_mod:"), AdminFilter())
async def remove_moderator_callback(callback: CallbackQuery):
    """Handle remove moderator callback."""
    user_id = int(callback.data.split(":")[2])
    
    async with async_session() as session:
        mod_service = ModerationService(session)
        success = await mod_service.remove_moderator(user_id)
        
        if success:
            await callback.message.edit_text(
                f"✅ Модератор {user_id} удалён",
                reply_markup=back_to_admin()
            )
        else:
            await callback.message.edit_text(
                "❌ Не удалось удалить модератора",
                reply_markup=back_to_admin()
            )
    await callback.answer()


@router.callback_query(F.data == "mod:add_moderator", AdminFilter())
async def add_moderator_callback(callback: CallbackQuery, state: FSMContext):
    """Handle add moderator callback."""
    await state.set_state(AdminStates.waiting_for_moderator_id)
    await callback.message.edit_text(
        "👮 Добавление модератора\n\n"
        "Введите Telegram ID пользователя:\n"
        "(можно переслать сообщение от пользователя)",
        reply_markup=back_to_admin()
    )
    await callback.answer()


@router.message(StateFilter(AdminStates.waiting_for_moderator_id), AdminFilter())
async def moderator_id_handler(message: Message, state: FSMContext):
    """Handle moderator ID input."""
    # Check if it's a forwarded message
    if message.forward_from:
        user_id = message.forward_from.id
    else:
        try:
            user_id = int(message.text.strip())
        except ValueError:
            await message.answer(
                "❌ Введите корректный ID пользователя (число).\n"
                "Или перешлите сообщение от пользователя.",
                reply_markup=back_to_admin()
            )
            return
    
    # Check if user is already admin
    if user_id in settings.admin_ids_list:
        await message.answer(
            "❌ Этот пользователь уже является администратором.",
            reply_markup=back_to_admin()
        )
        await state.clear()
        return
    
    async with async_session() as session:
        mod_service = ModerationService(session)
        
        # Check if already moderator
        if await mod_service.is_moderator(user_id):
            await message.answer(
                "❌ Этот пользователь уже является модератором.",
                reply_markup=back_to_admin()
            )
            await state.clear()
            return
        
        # Add moderator
        await mod_service.add_moderator(user_id, message.from_user.id)
        
        await message.answer(
            f"✅ Модератор добавлен!\n\n"
            f"🆔 ID: {user_id}",
            reply_markup=back_to_admin()
        )
    
    await state.clear()


# ==================== Close Button Handler ====================

@router.callback_query(F.data == "close")
async def close_message_callback(callback: CallbackQuery):
    """Handle close button callback - delete the message."""
    try:
        await callback.message.delete()
    except Exception:
        # Message might already be deleted or bot doesn't have permission
        await callback.answer("Не удалось удалить сообщение", show_alert=False)
        return
    await callback.answer()


# ==================== Cancel State Handler ====================

@router.callback_query(F.data.startswith("cancel:"), AdminFilter())
async def cancel_action_callback(callback: CallbackQuery, state: FSMContext):
    """Handle cancel action callback."""
    await state.clear()
    await callback.message.edit_text(
        "❌ Действие отменено",
        reply_markup=back_to_admin()
    )
    await callback.answer()

"""Inline keyboards for the bot."""

from typing import List, Optional, Any

from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton


def captcha_keyboard(options: List[int], user_id: int) -> InlineKeyboardMarkup:
    """
    Create captcha answer keyboard.
    
    Args:
        options: List of 4 answer options
        user_id: Telegram user ID (for callback data)
        
    Returns:
        InlineKeyboardMarkup with answer buttons
    """
    buttons = [
        InlineKeyboardButton(
            text=str(opt),
            callback_data=f"captcha:{user_id}:{opt}"
        ) for opt in options
    ]
    return InlineKeyboardMarkup(inline_keyboard=[buttons])


def close_button(user_id: int = None) -> InlineKeyboardMarkup:
    """
    Create close button for bot messages.
    
    Args:
        user_id: Optional user ID to restrict who can close
        
    Returns:
        InlineKeyboardMarkup with close button
    """
    callback_data = f"close:{user_id}" if user_id else "close"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Закрыть", callback_data=callback_data)]
    ])


def game_menu(user_id: int = None) -> InlineKeyboardMarkup:
    """
    Create game menu keyboard.
    
    Args:
        user_id: Optional user ID to restrict menu access
        
    Returns:
        InlineKeyboardMarkup with game options
    """
    suffix = f":{user_id}" if user_id else ""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎰 Слоты", callback_data=f"game:slots{suffix}")],
        [InlineKeyboardButton(text="✊ Камень-ножницы-бумага", callback_data=f"game:rps{suffix}")],
        [InlineKeyboardButton(text="🎲 Кости", callback_data=f"game:dice{suffix}")],
        [InlineKeyboardButton(text="💰 Баланс", callback_data=f"game:balance{suffix}")],
        [InlineKeyboardButton(text="🎁 Ежедневный бонус", callback_data=f"game:daily{suffix}")],
        [InlineKeyboardButton(text="❌ Закрыть", callback_data="close")]
    ])


def bet_keyboard(game_type: str, bets: List[int] = None, user_id: int = None) -> InlineKeyboardMarkup:
    """
    Create bet selection keyboard.
    
    Args:
        game_type: Type of game (slots, rps, dice)
        bets: List of bet amounts (default: [10, 25, 50, 100])
        user_id: Optional user ID to restrict menu access
        
    Returns:
        InlineKeyboardMarkup with bet options
    """
    if bets is None:
        bets = [10, 25, 50, 100]
    
    suffix = f":{user_id}" if user_id else ""
    
    buttons = [
        [InlineKeyboardButton(
            text=f"{bet} NC",
            callback_data=f"bet:{game_type}:{bet}{suffix}"
        )] for bet in bets
    ]
    buttons.append([InlineKeyboardButton(text="◀️ Назад", callback_data=f"game:menu{suffix}")])
    
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def rps_choice_keyboard(challenge_id: int, challenger_id: int, opponent_id: int) -> InlineKeyboardMarkup:
    """
    Create RPS choice keyboard.
    
    Args:
        challenge_id: Game challenge ID
        challenger_id: Challenger user ID
        opponent_id: Opponent user ID
        
    Returns:
        InlineKeyboardMarkup with RPS choices
    """
    # Include both participant IDs in callback for verification
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🪨 Камень", callback_data=f"rps:choice:{challenge_id}:rock:{challenger_id}:{opponent_id}"),
            InlineKeyboardButton(text="📄 Бумага", callback_data=f"rps:choice:{challenge_id}:paper:{challenger_id}:{opponent_id}"),
            InlineKeyboardButton(text="✂️ Ножницы", callback_data=f"rps:choice:{challenge_id}:scissors:{challenger_id}:{opponent_id}"),
        ]
    ])


def challenge_keyboard(game_type: str, challenge_id: int, bet: int, challenger_id: int) -> InlineKeyboardMarkup:
    """
    Create challenge accept keyboard.
    
    Args:
        game_type: Type of game (rps, dice)
        challenge_id: Game challenge ID
        bet: Bet amount
        challenger_id: ID of the challenger (for cancel button verification)
        
    Returns:
        InlineKeyboardMarkup with accept button
    """
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text=f"✅ Принять ({bet} NC)",
            callback_data=f"challenge:accept:{game_type}:{challenge_id}"
        )],
        [InlineKeyboardButton(
            text="❌ Отменить",
            callback_data=f"challenge:cancel:{challenge_id}:{challenger_id}"
        )]
    ])


# ==================== Admin Panel Keyboards ====================

def admin_menu() -> InlineKeyboardMarkup:
    """
    Create main admin menu keyboard.
    
    Returns:
        InlineKeyboardMarkup with admin options
    """
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 Статистика", callback_data="admin:stats")],
        [InlineKeyboardButton(text="🛡 Модерация", callback_data="admin:mod")],
        [InlineKeyboardButton(text="🎫 Промокоды", callback_data="admin:promo")],
        [InlineKeyboardButton(text="🎁 Розыгрыши", callback_data="admin:giveaway")],
        [InlineKeyboardButton(text="💰 Выдать NC", callback_data="admin:give_nc")],
        [InlineKeyboardButton(text="⚙️ Настройки", callback_data="admin:settings")],
        [InlineKeyboardButton(text="❌ Закрыть", callback_data="close")]
    ])


def moderation_menu() -> InlineKeyboardMarkup:
    """
    Create moderation menu keyboard.
    
    Returns:
        InlineKeyboardMarkup with moderation options
    """
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🚫 Забаненные", callback_data="mod:bans")],
        [InlineKeyboardButton(text="🔇 Замученные", callback_data="mod:mutes")],
        [InlineKeyboardButton(text="👮 Модераторы", callback_data="mod:moderators")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="admin:menu")],
        [InlineKeyboardButton(text="❌ Закрыть", callback_data="close")]
    ])


def stats_menu() -> InlineKeyboardMarkup:
    """
    Create statistics menu keyboard.
    
    Returns:
        InlineKeyboardMarkup with statistics options
    """
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📈 Сегодня", callback_data="stats:today")],
        [InlineKeyboardButton(text="📅 Неделя", callback_data="stats:week")],
        [InlineKeyboardButton(text="📆 Месяц", callback_data="stats:month")],
        [InlineKeyboardButton(text="🏆 Топ по мату", callback_data="stats:profanity")],
        [InlineKeyboardButton(text="⚔️ Топ по срачам", callback_data="stats:conflicts")],
        [InlineKeyboardButton(text="💀 Худшие сообщения", callback_data="stats:worst")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="admin:menu")],
        [InlineKeyboardButton(text="❌ Закрыть", callback_data="close")]
    ])


def giveaway_menu() -> InlineKeyboardMarkup:
    """
    Create giveaway menu keyboard.
    
    Returns:
        InlineKeyboardMarkup with giveaway options
    """
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Создать розыгрыш", callback_data="giveaway:create")],
        [InlineKeyboardButton(text="📋 Активные", callback_data="giveaway:active")],
        [InlineKeyboardButton(text="📜 История", callback_data="giveaway:history")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="admin:menu")],
        [InlineKeyboardButton(text="❌ Закрыть", callback_data="close")]
    ])


def promocode_menu() -> InlineKeyboardMarkup:
    """
    Create promocode menu keyboard.
    
    Returns:
        InlineKeyboardMarkup with promocode options
    """
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Создать промокод", callback_data="promo:create")],
        [InlineKeyboardButton(text="📋 Все промокоды", callback_data="promo:list")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="admin:menu")],
        [InlineKeyboardButton(text="❌ Закрыть", callback_data="close")]
    ])


def giveaway_participate(giveaway_id: int) -> InlineKeyboardMarkup:
    """
    Create giveaway participation button.
    
    Args:
        giveaway_id: Giveaway ID
        
    Returns:
        InlineKeyboardMarkup with participate button
    """
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎉 Участвовать", callback_data=f"giveaway:join:{giveaway_id}")],
    ])


def users_list(
    users: List[Any],
    action: str,
    page: int = 0,
    page_size: int = 5,
    id_attr: str = "user_id",
    name_attr: str = "first_name",
    username_attr: str = "username"
) -> InlineKeyboardMarkup:
    """
    Create paginated user list keyboard.
    
    Args:
        users: List of user objects (Ban, Mute, Moderator, or User)
        action: Action prefix for callback data (e.g., "mod:ban", "mod:mute")
        page: Current page number (0-indexed)
        page_size: Number of users per page
        id_attr: Attribute name for user ID
        name_attr: Attribute name for first name (optional)
        username_attr: Attribute name for username (optional)
        
    Returns:
        InlineKeyboardMarkup with user buttons and pagination
    """
    start = page * page_size
    end = start + page_size
    page_users = users[start:end]
    
    buttons = []
    for user in page_users:
        user_id = getattr(user, id_attr, None)
        first_name = getattr(user, name_attr, None) or "Пользователь"
        username = getattr(user, username_attr, None)
        
        # Format display name
        if username:
            display = f"{first_name} (@{username})"
        else:
            display = f"{first_name} (ID: {user_id})"
        
        buttons.append([InlineKeyboardButton(
            text=display,
            callback_data=f"{action}:user:{user_id}"
        )])
    
    # Pagination buttons
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="◀️", callback_data=f"{action}:page:{page-1}"))
    if end < len(users):
        nav.append(InlineKeyboardButton(text="▶️", callback_data=f"{action}:page:{page+1}"))
    if nav:
        buttons.append(nav)
    
    # Back button
    buttons.append([InlineKeyboardButton(text="◀️ Назад", callback_data="admin:mod")])
    buttons.append([InlineKeyboardButton(text="❌ Закрыть", callback_data="close")])
    
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def ban_user_actions(user_id: int) -> InlineKeyboardMarkup:
    """
    Create actions keyboard for a banned user.
    
    Args:
        user_id: Telegram user ID
        
    Returns:
        InlineKeyboardMarkup with unban button
    """
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Разбанить", callback_data=f"mod:unban:{user_id}")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="mod:bans")],
        [InlineKeyboardButton(text="❌ Закрыть", callback_data="close")]
    ])


def mute_user_actions(user_id: int) -> InlineKeyboardMarkup:
    """
    Create actions keyboard for a muted user.
    
    Args:
        user_id: Telegram user ID
        
    Returns:
        InlineKeyboardMarkup with unmute button
    """
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Размутить", callback_data=f"mod:unmute:{user_id}")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="mod:mutes")],
        [InlineKeyboardButton(text="❌ Закрыть", callback_data="close")]
    ])


def moderator_actions(user_id: int) -> InlineKeyboardMarkup:
    """
    Create actions keyboard for a moderator.
    
    Args:
        user_id: Telegram user ID
        
    Returns:
        InlineKeyboardMarkup with remove moderator button
    """
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Удалить модератора", callback_data=f"mod:remove_mod:{user_id}")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="mod:moderators")],
        [InlineKeyboardButton(text="❌ Закрыть", callback_data="close")]
    ])


def add_moderator_button() -> InlineKeyboardMarkup:
    """
    Create button to add a new moderator.
    
    Returns:
        InlineKeyboardMarkup with add moderator button
    """
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Добавить модератора", callback_data="mod:add_moderator")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="admin:mod")],
        [InlineKeyboardButton(text="❌ Закрыть", callback_data="close")]
    ])


def promocode_list(
    promocodes: List[Any],
    page: int = 0,
    page_size: int = 5
) -> InlineKeyboardMarkup:
    """
    Create paginated promocode list keyboard.
    
    Args:
        promocodes: List of Promocode objects
        page: Current page number (0-indexed)
        page_size: Number of promocodes per page
        
    Returns:
        InlineKeyboardMarkup with promocode buttons and pagination
    """
    start = page * page_size
    end = start + page_size
    page_promos = promocodes[start:end]
    
    buttons = []
    for promo in page_promos:
        uses_text = f"{promo.current_uses}"
        if promo.max_uses:
            uses_text += f"/{promo.max_uses}"
        
        display = f"🎫 {promo.code} ({promo.nc_amount} NC, {uses_text})"
        buttons.append([InlineKeyboardButton(
            text=display,
            callback_data=f"promo:view:{promo.id}"
        )])
    
    # Pagination buttons
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="◀️", callback_data=f"promo:page:{page-1}"))
    if end < len(promocodes):
        nav.append(InlineKeyboardButton(text="▶️", callback_data=f"promo:page:{page+1}"))
    if nav:
        buttons.append(nav)
    
    # Back button
    buttons.append([InlineKeyboardButton(text="◀️ Назад", callback_data="admin:promo")])
    buttons.append([InlineKeyboardButton(text="❌ Закрыть", callback_data="close")])
    
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def promocode_actions(promocode_id: int, code: str) -> InlineKeyboardMarkup:
    """
    Create actions keyboard for a promocode.
    
    Args:
        promocode_id: Promocode ID
        code: Promocode string
        
    Returns:
        InlineKeyboardMarkup with delete button
    """
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Удалить", callback_data=f"promo:delete:{code}")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="promo:list")],
        [InlineKeyboardButton(text="❌ Закрыть", callback_data="close")]
    ])


def giveaway_list(
    giveaways: List[Any],
    page: int = 0,
    page_size: int = 5,
    is_active: bool = True
) -> InlineKeyboardMarkup:
    """
    Create paginated giveaway list keyboard.
    
    Args:
        giveaways: List of Giveaway objects
        page: Current page number (0-indexed)
        page_size: Number of giveaways per page
        is_active: Whether showing active or past giveaways
        
    Returns:
        InlineKeyboardMarkup with giveaway buttons and pagination
    """
    start = page * page_size
    end = start + page_size
    page_giveaways = giveaways[start:end]
    
    buttons = []
    for giveaway in page_giveaways:
        if giveaway.prize_type == "nc":
            prize = f"{giveaway.prize_amount} NC"
        else:
            prize = giveaway.prize_description[:20] + "..." if len(giveaway.prize_description or "") > 20 else (giveaway.prize_description or "Приз")
        
        status_emoji = "🟢" if giveaway.status == "active" else ("✅" if giveaway.status == "completed" else "❌")
        display = f"{status_emoji} {prize} ({giveaway.winner_count} поб.)"
        
        buttons.append([InlineKeyboardButton(
            text=display,
            callback_data=f"giveaway:view:{giveaway.id}"
        )])
    
    # Pagination buttons
    action = "giveaway:active" if is_active else "giveaway:history"
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="◀️", callback_data=f"{action}:page:{page-1}"))
    if end < len(giveaways):
        nav.append(InlineKeyboardButton(text="▶️", callback_data=f"{action}:page:{page+1}"))
    if nav:
        buttons.append(nav)
    
    # Back button
    buttons.append([InlineKeyboardButton(text="◀️ Назад", callback_data="admin:giveaway")])
    buttons.append([InlineKeyboardButton(text="❌ Закрыть", callback_data="close")])
    
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def giveaway_actions(giveaway_id: int, is_active: bool = True) -> InlineKeyboardMarkup:
    """
    Create actions keyboard for a giveaway.
    
    Args:
        giveaway_id: Giveaway ID
        is_active: Whether the giveaway is active
        
    Returns:
        InlineKeyboardMarkup with action buttons
    """
    buttons = []
    
    if is_active:
        buttons.append([InlineKeyboardButton(
            text="🎲 Завершить досрочно",
            callback_data=f"giveaway:draw:{giveaway_id}"
        )])
        buttons.append([InlineKeyboardButton(
            text="❌ Отменить",
            callback_data=f"giveaway:cancel:{giveaway_id}"
        )])
    
    buttons.append([InlineKeyboardButton(text="◀️ Назад", callback_data="giveaway:active" if is_active else "giveaway:history")])
    buttons.append([InlineKeyboardButton(text="❌ Закрыть", callback_data="close")])
    
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def confirm_action(action: str, item_id: str) -> InlineKeyboardMarkup:
    """
    Create confirmation keyboard for destructive actions.
    
    Args:
        action: Action to confirm (e.g., "unban", "delete_promo")
        item_id: ID of the item to act on
        
    Returns:
        InlineKeyboardMarkup with confirm/cancel buttons
    """
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Да", callback_data=f"confirm:{action}:{item_id}"),
            InlineKeyboardButton(text="❌ Нет", callback_data=f"cancel:{action}:{item_id}")
        ]
    ])


def back_to_admin() -> InlineKeyboardMarkup:
    """
    Create simple back to admin menu keyboard.
    
    Returns:
        InlineKeyboardMarkup with back button
    """
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="◀️ Назад в меню", callback_data="admin:menu")],
        [InlineKeyboardButton(text="❌ Закрыть", callback_data="close")]
    ])


# ==================== Chat Statistics Keyboards ====================

def chat_stats_menu(user_id: int) -> InlineKeyboardMarkup:
    """
    Create chat statistics menu keyboard.
    
    Args:
        user_id: User ID to restrict menu access
        
    Returns:
        InlineKeyboardMarkup with statistics options
    """
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📈 Сегодня", callback_data=f"chatstats:today:{user_id}")],
        [InlineKeyboardButton(text="📅 Неделя", callback_data=f"chatstats:week:{user_id}")],
        [InlineKeyboardButton(text="📆 Месяц", callback_data=f"chatstats:month:{user_id}")],
        [InlineKeyboardButton(text="📊 Всё время", callback_data=f"chatstats:all:{user_id}")],
        [InlineKeyboardButton(text="❌ Закрыть", callback_data="close")]
    ])


def chat_top_menu(user_id: int) -> InlineKeyboardMarkup:
    """
    Create chat top/leaderboard menu keyboard.
    
    Args:
        user_id: User ID to restrict menu access
        
    Returns:
        InlineKeyboardMarkup with leaderboard options
    """
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏆 Топ по мату", callback_data=f"chattop:profanity:{user_id}")],
        [InlineKeyboardButton(text="⚔️ Топ по срачам", callback_data=f"chattop:conflicts:{user_id}")],
        [InlineKeyboardButton(text="💬 Топ по сообщениям", callback_data=f"chattop:messages:{user_id}")],
        [InlineKeyboardButton(text="❌ Закрыть", callback_data="close")]
    ])


def chat_top_period_menu(top_type: str, user_id: int) -> InlineKeyboardMarkup:
    """
    Create period selection menu for leaderboards.
    
    Args:
        top_type: Type of leaderboard (profanity, conflicts, messages)
        user_id: User ID to restrict menu access
        
    Returns:
        InlineKeyboardMarkup with period options
    """
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📈 Сегодня", callback_data=f"chattop:{top_type}:today:{user_id}")],
        [InlineKeyboardButton(text="📅 Неделя", callback_data=f"chattop:{top_type}:week:{user_id}")],
        [InlineKeyboardButton(text="📆 Месяц", callback_data=f"chattop:{top_type}:month:{user_id}")],
        [InlineKeyboardButton(text="📊 Всё время", callback_data=f"chattop:{top_type}:all:{user_id}")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data=f"chattop:menu:{user_id}")],
        [InlineKeyboardButton(text="❌ Закрыть", callback_data="close")]
    ])


def chat_stats_back(user_id: int) -> InlineKeyboardMarkup:
    """
    Create back button for chat statistics.
    
    Args:
        user_id: User ID to restrict menu access
        
    Returns:
        InlineKeyboardMarkup with back button
    """
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="◀️ Назад", callback_data=f"chatstats:menu:{user_id}")],
        [InlineKeyboardButton(text="❌ Закрыть", callback_data="close")]
    ])


def chat_top_back(top_type: str, user_id: int) -> InlineKeyboardMarkup:
    """
    Create back button for chat leaderboards.
    
    Args:
        top_type: Type of leaderboard to return to
        user_id: User ID to restrict menu access
        
    Returns:
        InlineKeyboardMarkup with back button
    """
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="◀️ Назад", callback_data=f"chattop:{top_type}:{user_id}")],
        [InlineKeyboardButton(text="❌ Закрыть", callback_data="close")]
    ])


# ==================== Conflict Keyboards ====================

def conflict_menu(user_id: int) -> InlineKeyboardMarkup:
    """
    Create conflict history menu keyboard.
    
    Args:
        user_id: User ID to restrict menu access
        
    Returns:
        InlineKeyboardMarkup with conflict options
    """
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📋 Последние конфликты", callback_data=f"conflict:list:{user_id}")],
        [InlineKeyboardButton(text="🏆 Топ срачеров", callback_data=f"conflict:top:{user_id}")],
        [InlineKeyboardButton(text="❌ Закрыть", callback_data="close")]
    ])


def conflict_list_keyboard(conflicts: List[Any], user_id: int, page: int = 0) -> InlineKeyboardMarkup:
    """
    Create paginated conflict list keyboard.
    
    Args:
        conflicts: List of Conflict objects
        user_id: User ID to restrict menu access
        page: Current page number
        
    Returns:
        InlineKeyboardMarkup with conflict buttons
    """
    page_size = 5
    start = page * page_size
    end = start + page_size
    page_conflicts = conflicts[start:end]
    
    buttons = []
    for conflict in page_conflicts:
        # Format: "⚔️ Причина... (2 участника)"
        reason_short = conflict.reason[:30] + "..." if len(conflict.reason) > 30 else conflict.reason
        participant_count = len(conflict.participants) if conflict.participants else 0
        display = f"⚔️ {reason_short} ({participant_count} уч.)"
        
        buttons.append([InlineKeyboardButton(
            text=display,
            callback_data=f"conflict:view:{conflict.id}:{user_id}"
        )])
    
    # Pagination
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="◀️", callback_data=f"conflict:list:{user_id}:{page-1}"))
    if end < len(conflicts):
        nav.append(InlineKeyboardButton(text="▶️", callback_data=f"conflict:list:{user_id}:{page+1}"))
    if nav:
        buttons.append(nav)
    
    buttons.append([InlineKeyboardButton(text="◀️ Назад", callback_data=f"conflict:menu:{user_id}")])
    buttons.append([InlineKeyboardButton(text="❌ Закрыть", callback_data="close")])
    
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def conflict_back(user_id: int) -> InlineKeyboardMarkup:
    """Back button for conflict details."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="◀️ Назад", callback_data=f"conflict:list:{user_id}")],
        [InlineKeyboardButton(text="❌ Закрыть", callback_data="close")]
    ])



# ==================== Personal Stats Keyboards ====================

def me_menu(user_id: int) -> InlineKeyboardMarkup:
    """
    Create personal stats menu keyboard.
    
    Args:
        user_id: User ID to restrict menu access
        
    Returns:
        InlineKeyboardMarkup with personal stats options
    """
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 Моя статистика", callback_data=f"me:stats:{user_id}")],
        [InlineKeyboardButton(text="⚔️ Мои срачи", callback_data=f"me:conflicts:{user_id}")],
        [InlineKeyboardButton(text="🔄 Обновить карму", callback_data=f"me:karma:{user_id}")],
        [InlineKeyboardButton(text="❌ Закрыть", callback_data="close")]
    ])


def me_back(user_id: int) -> InlineKeyboardMarkup:
    """Back button for personal stats."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="◀️ Назад", callback_data=f"me:menu:{user_id}")],
        [InlineKeyboardButton(text="❌ Закрыть", callback_data="close")]
    ])


# ==================== Settings Keyboards ====================

def settings_menu(settings: dict) -> InlineKeyboardMarkup:
    """
    Create settings menu keyboard with toggles.
    
    Args:
        settings: Dict of {key: (value, description)}
        
    Returns:
        InlineKeyboardMarkup with setting toggles
    """
    # Setting display names and emojis
    setting_display = {
        "captcha_enabled": ("🔐", "Капча"),
        "games_enabled": ("🎮", "Игры"),
        "stats_enabled": ("📊", "Статистика"),
        "giveaways_enabled": ("🎁", "Розыгрыши"),
        "promocodes_enabled": ("🎫", "Промокоды"),
        "ai_analysis_enabled": ("🤖", "AI анализ"),
        "profanity_filter_enabled": ("🤬", "Фильтр мата"),
        "conflict_detection_enabled": ("⚔️", "Детекция конфликтов"),
    }
    
    buttons = []
    for key, (value, description) in settings.items():
        emoji, name = setting_display.get(key, ("⚙️", key))
        status = "✅" if value else "❌"
        buttons.append([InlineKeyboardButton(
            text=f"{emoji} {name}: {status}",
            callback_data=f"settings:toggle:{key}"
        )])
    
    buttons.append([InlineKeyboardButton(text="◀️ Назад", callback_data="admin:menu")])
    buttons.append([InlineKeyboardButton(text="❌ Закрыть", callback_data="close")])
    
    return InlineKeyboardMarkup(inline_keyboard=buttons)


# ==================== Help Keyboard ====================

def help_menu(user_id: int) -> InlineKeyboardMarkup:
    """
    Create help menu keyboard.
    
    Args:
        user_id: User ID to restrict menu access
        
    Returns:
        InlineKeyboardMarkup with help categories
    """
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎮 Игры", callback_data=f"help:games:{user_id}")],
        [InlineKeyboardButton(text="📊 Статистика", callback_data=f"help:stats:{user_id}")],
        [InlineKeyboardButton(text="🛡 Модерация", callback_data=f"help:mod:{user_id}")],
        [InlineKeyboardButton(text="❌ Закрыть", callback_data="close")]
    ])


def help_back(user_id: int) -> InlineKeyboardMarkup:
    """Back button for help sections."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="◀️ Назад", callback_data=f"help:menu:{user_id}")],
        [InlineKeyboardButton(text="❌ Закрыть", callback_data="close")]
    ])

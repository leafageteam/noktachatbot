"""Scheduled tasks for the Nokta Chat Bot using APScheduler.

This module contains all scheduled tasks:
- Daily summary generation at 00:00 MSK
- Expired restrictions check (bans/mutes) every minute
- Captcha timeout check every minute
- Giveaway endings check every 5 minutes

Requirements: 2.5, 3.5, 6.1-6.5, 14.6, 17.5
"""

import logging
from typing import Optional

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from bot.config import settings
from bot.models.base import async_session
from bot.services.moderation import ModerationService
from bot.services.captcha import CaptchaService
from bot.services.giveaway import GiveawayService
from bot.services.game import GameService
from bot.services.stats import StatsService
from bot.services.ai_analyzer import AIAnalyzerService, get_ai_analyzer
from bot.keyboards.inline import close_button

logger = logging.getLogger(__name__)

# Global scheduler instance
scheduler: Optional[AsyncIOScheduler] = None

# Global bot instance (set during initialization)
_bot: Optional[Bot] = None


def get_scheduler() -> AsyncIOScheduler:
    """Get or create the global scheduler instance."""
    global scheduler
    if scheduler is None:
        scheduler = AsyncIOScheduler(timezone="Europe/Moscow")
    return scheduler


def set_bot(bot: Bot) -> None:
    """Set the bot instance for scheduled tasks."""
    global _bot
    _bot = bot


def get_bot() -> Optional[Bot]:
    """Get the bot instance."""
    return _bot


async def daily_summary_task():
    """
    Generate and send daily summary at 00:00 MSK.
    Also updates karma for all active users.
    
    Selects AI model based on message count:
    - >500 messages: gemini-2.0-flash
    - <=500 messages: gemini-2.0-flash-lite
    
    Requirements: 6.1-6.5
    """
    bot = get_bot()
    if not bot:
        logger.error("Bot instance not available for daily summary")
        return
    
    logger.info("Starting daily summary generation...")
    
    try:
        async with async_session() as session:
            # Update karma for all users
            await _update_all_karma(session)
            
            # Get daily statistics
            stats_service = StatsService(session)
            daily_stats = await stats_service.get_daily_stats()
            
            # Generate summary using AI
            ai_service = AIAnalyzerService()
            summary = await ai_service.generate_daily_summary(
                messages_count=daily_stats.total_messages,
                stats=daily_stats
            )
            
            # Send summary to chat
            await bot.send_message(
                chat_id=settings.CHAT_ID,
                text=summary,
                reply_markup=close_button()
            )
            
            logger.info(f"Daily summary sent. Messages today: {daily_stats.total_messages}")
            
    except Exception as e:
        logger.error(f"Error generating daily summary: {e}")


async def _update_all_karma(session):
    """Update karma for all users based on daily activity."""
    from sqlalchemy import select
    from bot.models.user import User
    from bot.services.stats import PersonalStatsService
    
    try:
        result = await session.execute(select(User))
        users = result.scalars().all()
        
        stats_service = PersonalStatsService(session)
        
        updated = 0
        for user in users:
            try:
                await stats_service.update_karma(user.id)
                updated += 1
            except Exception as e:
                logger.warning(f"Failed to update karma for user {user.id}: {e}")
        
        logger.info(f"Updated karma for {updated} users")
        
    except Exception as e:
        logger.error(f"Error updating all karma: {e}")


async def check_restrictions_task():
    """
    Check and remove expired bans and mutes every minute.
    
    Automatically unbans/unmutes users when their restriction expires.
    
    Requirements: 2.5, 3.5
    """
    bot = get_bot()
    if not bot:
        logger.error("Bot instance not available for restrictions check")
        return
    
    try:
        async with async_session() as session:
            moderation_service = ModerationService(session)
            unbanned_ids, unmuted_ids = await moderation_service.check_expired_restrictions()
            
            # Unban users in Telegram
            for user_id in unbanned_ids:
                try:
                    await bot.unban_chat_member(
                        chat_id=settings.CHAT_ID,
                        user_id=user_id,
                        only_if_banned=True
                    )
                    logger.info(f"Auto-unbanned user {user_id}")
                except Exception as e:
                    logger.warning(f"Failed to unban user {user_id}: {e}")
            
            # Unmute users in Telegram (restore permissions)
            for user_id in unmuted_ids:
                try:
                    from aiogram.types import ChatPermissions
                    await bot.restrict_chat_member(
                        chat_id=settings.CHAT_ID,
                        user_id=user_id,
                        permissions=ChatPermissions(
                            can_send_messages=True,
                            can_send_media_messages=True,
                            can_send_other_messages=True,
                            can_add_web_page_previews=True
                        )
                    )
                    logger.info(f"Auto-unmuted user {user_id}")
                except Exception as e:
                    logger.warning(f"Failed to unmute user {user_id}: {e}")
            
            if unbanned_ids or unmuted_ids:
                logger.info(f"Restrictions check: unbanned {len(unbanned_ids)}, unmuted {len(unmuted_ids)}")
                
    except Exception as e:
        logger.error(f"Error checking restrictions: {e}")


async def check_captcha_timeouts_task():
    """
    Check and handle expired captchas every minute.
    
    Users who fail to pass captcha within 5 minutes are kicked from the chat.
    
    Requirements: 14.6
    """
    bot = get_bot()
    if not bot:
        logger.error("Bot instance not available for captcha check")
        return
    
    try:
        async with async_session() as session:
            captcha_service = CaptchaService(session)
            expired_user_ids = await captcha_service.cleanup_expired()
            
            # Kick users who failed captcha
            for user_id in expired_user_ids:
                try:
                    # Ban then unban to kick (removes user without permanent ban)
                    await bot.ban_chat_member(
                        chat_id=settings.CHAT_ID,
                        user_id=user_id
                    )
                    await bot.unban_chat_member(
                        chat_id=settings.CHAT_ID,
                        user_id=user_id
                    )
                    logger.info(f"Kicked user {user_id} for captcha timeout")
                except Exception as e:
                    logger.warning(f"Failed to kick user {user_id}: {e}")
            
            if expired_user_ids:
                logger.info(f"Captcha check: kicked {len(expired_user_ids)} users")
                
    except Exception as e:
        logger.error(f"Error checking captcha timeouts: {e}")


async def check_giveaway_endings_task():
    """
    Check and process ended giveaways every 5 minutes.
    
    Draws winners for expired giveaways and announces results.
    NC prizes are automatically distributed to winners.
    Original giveaway message is deleted before announcing winners.
    
    Requirements: 17.5
    """
    bot = get_bot()
    if not bot:
        logger.error("Bot instance not available for giveaway check")
        return
    
    try:
        async with async_session() as session:
            giveaway_service = GiveawayService(session)
            game_service = GameService(session)
            
            # Find expired giveaways
            expired_giveaways = await giveaway_service.check_expired_giveaways()
            
            for giveaway in expired_giveaways:
                try:
                    # Save message_id before drawing winners
                    original_message_id = giveaway.message_id
                    
                    # Draw winners (NC prizes are auto-distributed)
                    winners = await giveaway_service.draw_winners(
                        giveaway.id,
                        game_service=game_service
                    )
                    
                    # Unpin and delete original giveaway message
                    try:
                        await bot.unpin_chat_message(settings.CHAT_ID, original_message_id)
                    except Exception as e:
                        logger.warning(f"Could not unpin giveaway message {original_message_id}: {e}")
                    
                    try:
                        await bot.delete_message(settings.CHAT_ID, original_message_id)
                    except Exception as e:
                        logger.warning(f"Could not delete giveaway message {original_message_id}: {e}")
                    
                    # Announce winners
                    await _announce_giveaway_winners(bot, giveaway, winners)
                    
                    logger.info(f"Giveaway {giveaway.id} completed with {len(winners)} winners")
                    
                except Exception as e:
                    logger.error(f"Error processing giveaway {giveaway.id}: {e}")
            
            if expired_giveaways:
                logger.info(f"Giveaway check: processed {len(expired_giveaways)} giveaways")
                
    except Exception as e:
        logger.error(f"Error checking giveaway endings: {e}")


async def _announce_giveaway_winners(bot: Bot, giveaway, winners: list):
    """
    Announce giveaway winners in the chat.
    
    Args:
        bot: Bot instance
        giveaway: Giveaway object
        winners: List of winner user IDs
    """
    import json
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    from sqlalchemy import select
    from bot.models.user import User
    
    if not winners:
        # No participants
        text = (
            "🎁 <b>Розыгрыш завершён!</b>\n\n"
            f"К сожалению, никто не участвовал в розыгрыше.\n"
        )
        admin_close_kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Закрыть", callback_data="giveaway:close_announce")]
        ])
    else:
        # Get winner usernames from database
        winner_users = {}
        async with async_session() as session:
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
        
        # Parse custom prizes
        custom_prizes = None
        if giveaway.custom_prizes:
            try:
                custom_prizes = json.loads(giveaway.custom_prizes)
            except:
                pass
        
        # Get distribution mode
        mode = giveaway.distribution_mode or "equal"
        
        # Build winner lines
        winner_lines = []
        if giveaway.prize_type == "nc":
            # Calculate prize amounts
            total = giveaway.prize_amount or 0
            winner_count = len(winners)
            
            if mode == "custom" and custom_prizes:
                amounts = custom_prizes[:winner_count]
                while len(amounts) < winner_count:
                    amounts.append(0)
            elif mode == "equal":
                per_winner = total // winner_count
                amounts = [per_winner] * winner_count
            else:  # places
                if winner_count == 1:
                    amounts = [total]
                elif winner_count == 2:
                    amounts = [int(total * 0.6), int(total * 0.4)]
                elif winner_count == 3:
                    amounts = [int(total * 0.5), int(total * 0.3), int(total * 0.2)]
                else:
                    first_prize = int(total * 0.4)
                    remaining = total - first_prize
                    per_other = remaining // (winner_count - 1)
                    amounts = [first_prize] + [per_other] * (winner_count - 1)
            
            for i, user_id in enumerate(winners):
                place_emoji = "🥇" if i == 0 else "🥈" if i == 1 else "🥉" if i == 2 else f"{i+1}."
                username = winner_users.get(user_id, f"User {user_id}")
                amount = amounts[i] if i < len(amounts) else 0
                winner_lines.append(f"{place_emoji} {username} — {amount} NC")
            
            prize_text = f"{giveaway.prize_amount} NC"
            delivery_text = "NC автоматически начислены на баланс!"
        else:
            # Custom prizes
            for i, user_id in enumerate(winners):
                place_emoji = "🥇" if i == 0 else "🥈" if i == 1 else "🥉" if i == 2 else f"{i+1}."
                username = winner_users.get(user_id, f"User {user_id}")
                if custom_prizes and i < len(custom_prizes):
                    prize = custom_prizes[i]
                    winner_lines.append(f"{place_emoji} {username} — {prize}")
                else:
                    winner_lines.append(f"{place_emoji} {username}")
            
            prize_text = giveaway.prize_description or "Приз"
            delivery_text = "Администратор свяжется с вами для вручения приза."
        
        participant_count = await _get_participant_count(giveaway.id)
        
        text = (
            "🎉 <b>Розыгрыш завершён!</b>\n\n"
            f"🎯 Приз: {prize_text}\n"
            f"👥 Участников: {participant_count}\n\n"
            f"🏆 <b>Победители:</b>\n" + "\n".join(winner_lines) + "\n\n"
            f"{delivery_text}"
        )
        
        # Admin-only close button
        admin_close_kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Закрыть", callback_data="giveaway:close_announce")]
        ])
    
    try:
        await bot.send_message(
            chat_id=settings.CHAT_ID,
            text=text,
            reply_markup=admin_close_kb
        )
    except Exception as e:
        logger.error(f"Failed to announce giveaway winners: {e}")


async def _get_participant_count(giveaway_id: int) -> int:
    """Get participant count for a giveaway."""
    async with async_session() as session:
        giveaway_service = GiveawayService(session)
        return await giveaway_service.get_participant_count(giveaway_id)


async def analyze_conflicts_task():
    """
    Analyze queued messages for conflicts every 30 minutes.
    
    Uses Gemini API to detect conflicts in batched messages.
    Saves conflict with reason and participants to database.
    
    Requirements: 4.3
    """
    logger.info("Starting batch conflict analysis...")
    
    try:
        # Get AI analyzer and run batch analysis
        ai_analyzer = get_ai_analyzer()
        result = await ai_analyzer.analyze_conflicts_batch()
        
        if not result or not result.has_conflict:
            logger.info("No conflicts detected in batch analysis")
            return
        
        # Save conflict to database
        async with async_session() as session:
            from bot.models.conflict import Conflict
            from bot.models.user import User
            from sqlalchemy import select
            
            # Create conflict record
            conflict = Conflict(
                reason=result.reason,
                participants=result.participants,
                message_count=len(result.sample_messages),
                sample_messages=result.sample_messages
            )
            session.add(conflict)
            
            # Update conflict counts for participants
            for participant in result.participants:
                user_id = participant.get("user_id")
                if user_id:
                    db_user = await session.execute(
                        select(User).where(User.id == user_id)
                    )
                    db_user = db_user.scalar_one_or_none()
                    
                    if db_user:
                        db_user.conflict_count += 1
                        logger.info(f"Conflict count updated for user {user_id}")
            
            await session.commit()
            
        logger.info(f"Conflict saved: {result.reason}")
        
    except Exception as e:
        logger.error(f"Error in conflict analysis task: {e}")


def setup_scheduler(bot: Bot) -> AsyncIOScheduler:
    """
    Set up and configure the scheduler with all tasks.
    
    Args:
        bot: Bot instance for sending messages
        
    Returns:
        Configured AsyncIOScheduler instance
    """
    set_bot(bot)
    sched = get_scheduler()
    
    # Daily summary at 00:00 MSK
    sched.add_job(
        daily_summary_task,
        CronTrigger(hour=0, minute=0, timezone="Europe/Moscow"),
        id="daily_summary",
        replace_existing=True,
        name="Daily Summary"
    )
    
    # Check restrictions every minute
    sched.add_job(
        check_restrictions_task,
        IntervalTrigger(minutes=1),
        id="check_restrictions",
        replace_existing=True,
        name="Check Restrictions"
    )
    
    # Check captcha timeouts every minute
    sched.add_job(
        check_captcha_timeouts_task,
        IntervalTrigger(minutes=1),
        id="check_captcha_timeouts",
        replace_existing=True,
        name="Check Captcha Timeouts"
    )
    
    # Check giveaway endings every 5 minutes
    sched.add_job(
        check_giveaway_endings_task,
        IntervalTrigger(minutes=5),
        id="check_giveaway_endings",
        replace_existing=True,
        name="Check Giveaway Endings"
    )
    
    # Analyze conflicts every 30 minutes
    sched.add_job(
        analyze_conflicts_task,
        IntervalTrigger(minutes=30),
        id="analyze_conflicts",
        replace_existing=True,
        name="Analyze Conflicts Batch"
    )
    
    logger.info("Scheduler configured with all tasks")
    return sched


def start_scheduler():
    """Start the scheduler if not already running."""
    sched = get_scheduler()
    if not sched.running:
        sched.start()
        logger.info("Scheduler started")


def stop_scheduler():
    """Stop the scheduler if running."""
    sched = get_scheduler()
    if sched.running:
        sched.shutdown(wait=False)
        logger.info("Scheduler stopped")

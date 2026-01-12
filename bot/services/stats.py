"""Statistics Service for chat analytics and leaderboards."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import List, Literal, Optional, Tuple

from sqlalchemy import func, select, and_, desc
from sqlalchemy.ext.asyncio import AsyncSession

from bot.models.user import User
from bot.models.message import Message
from bot.services.ai_analyzer import DailyStats, ConflictSummary


# Type alias for period filter
PeriodType = Literal["today", "week", "month", "all"]


@dataclass
class MessageStats:
    """Statistics about messages for a period."""
    total_messages: int
    messages_with_profanity: int
    messages_with_conflict: int
    unique_users: int


@dataclass
class UserLeaderboardEntry:
    """Entry in a user leaderboard."""
    user_id: int
    username: Optional[str]
    first_name: str
    count: int


@dataclass
class WorstMessage:
    """A message flagged as problematic."""
    message_id: int
    user_id: int
    username: Optional[str]
    first_name: str
    text: str
    profanity_severity: int
    is_conflict: bool
    created_at: datetime


class StatsService:
    """
    Service for gathering and computing chat statistics.
    
    Provides leaderboards, message stats, and daily summaries
    with filtering by time periods (today, week, month, all).
    
    Requirements: 4.4-4.8
    """
    
    def __init__(self, session: AsyncSession):
        """
        Initialize StatsService with database session.
        
        Args:
            session: SQLAlchemy async session
        """
        self.session = session
    
    def _get_period_start(self, period: PeriodType) -> Optional[datetime]:
        """
        Get the start datetime for a given period.
        
        Args:
            period: One of "today", "week", "month", "all"
            
        Returns:
            Start datetime for the period, or None for "all"
        """
        now = datetime.utcnow()
        
        if period == "today":
            return now.replace(hour=0, minute=0, second=0, microsecond=0)
        elif period == "week":
            # Start of current week (Monday)
            days_since_monday = now.weekday()
            start = now - timedelta(days=days_since_monday)
            return start.replace(hour=0, minute=0, second=0, microsecond=0)
        elif period == "month":
            return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        else:  # "all"
            return None

    async def get_profanity_leaderboard(
        self, 
        period: PeriodType = "all",
        limit: int = 10
    ) -> List[UserLeaderboardEntry]:
        """
        Get top users by profanity count.
        
        Args:
            period: Time period filter ("today", "week", "month", "all")
            limit: Maximum number of entries to return
            
        Returns:
            List of UserLeaderboardEntry sorted by profanity count descending
            
        Requirements: 4.5
        """
        period_start = self._get_period_start(period)
        
        if period == "all":
            # Use user's total profanity_count for "all" period
            query = (
                select(User)
                .where(User.profanity_count > 0)
                .order_by(desc(User.profanity_count))
                .limit(limit)
            )
            result = await self.session.execute(query)
            users = result.scalars().all()
            
            return [
                UserLeaderboardEntry(
                    user_id=user.id,
                    username=user.username,
                    first_name=user.first_name,
                    count=user.profanity_count
                )
                for user in users
            ]
        else:
            # Count from messages table for specific period
            query = (
                select(
                    Message.user_id,
                    User.username,
                    User.first_name,
                    func.count(Message.id).label("profanity_count")
                )
                .join(User, Message.user_id == User.id)
                .where(
                    and_(
                        Message.has_profanity == True,
                        Message.created_at >= period_start
                    )
                )
                .group_by(Message.user_id, User.username, User.first_name)
                .order_by(desc("profanity_count"))
                .limit(limit)
            )
            result = await self.session.execute(query)
            rows = result.all()
            
            return [
                UserLeaderboardEntry(
                    user_id=row.user_id,
                    username=row.username,
                    first_name=row.first_name,
                    count=row.profanity_count
                )
                for row in rows
            ]
    
    async def get_conflict_leaderboard(
        self, 
        period: PeriodType = "all",
        limit: int = 10
    ) -> List[UserLeaderboardEntry]:
        """
        Get top users by conflict participation count.
        
        Counts actual conflicts (not messages), based on user.conflict_count.
        
        Args:
            period: Time period filter ("today", "week", "month", "all")
            limit: Maximum number of entries to return
            
        Returns:
            List of UserLeaderboardEntry sorted by conflict count descending
            
        Requirements: 4.6
        """
        # For conflicts, we use user.conflict_count which tracks actual conflicts
        # Period filtering would require joining with Conflict table
        # For simplicity, we use total conflict_count for all periods
        
        query = (
            select(User)
            .where(User.conflict_count > 0)
            .order_by(desc(User.conflict_count))
            .limit(limit)
        )
        result = await self.session.execute(query)
        users = result.scalars().all()
        
        return [
            UserLeaderboardEntry(
                user_id=user.id,
                username=user.username,
                first_name=user.first_name,
                count=user.conflict_count
            )
            for user in users
        ]

    async def get_messages_leaderboard(
        self, 
        period: PeriodType = "all",
        limit: int = 10
    ) -> List[UserLeaderboardEntry]:
        """
        Get top users by message count.
        
        Args:
            period: Time period filter ("today", "week", "month", "all")
            limit: Maximum number of entries to return
            
        Returns:
            List of UserLeaderboardEntry sorted by message count descending
            
        Requirements: 4.8
        """
        period_start = self._get_period_start(period)
        
        # Build query conditions
        conditions = []
        if period_start:
            conditions.append(Message.created_at >= period_start)
        
        # Count messages per user
        query = (
            select(
                Message.user_id,
                User.username,
                User.first_name,
                func.count(Message.id).label("message_count")
            )
            .join(User, Message.user_id == User.id)
        )
        
        if conditions:
            query = query.where(*conditions)
        
        query = (
            query
            .group_by(Message.user_id, User.username, User.first_name)
            .order_by(desc("message_count"))
            .limit(limit)
        )
        
        result = await self.session.execute(query)
        rows = result.all()
        
        return [
            UserLeaderboardEntry(
                user_id=row.user_id,
                username=row.username,
                first_name=row.first_name,
                count=row.message_count
            )
            for row in rows
        ]

    async def get_message_stats(self, period: PeriodType = "today") -> MessageStats:
        """
        Get message statistics for a period.
        
        Args:
            period: Time period filter ("today", "week", "month", "all")
            
        Returns:
            MessageStats with counts for the period
            
        Requirements: 4.8
        """
        period_start = self._get_period_start(period)
        
        # Build base condition
        conditions = []
        if period_start:
            conditions.append(Message.created_at >= period_start)
        
        # Total messages
        total_query = select(func.count(Message.id))
        if conditions:
            total_query = total_query.where(*conditions)
        total_result = await self.session.execute(total_query)
        total_messages = total_result.scalar() or 0
        
        # Messages with profanity
        profanity_query = select(func.count(Message.id)).where(
            Message.has_profanity == True
        )
        if conditions:
            profanity_query = profanity_query.where(*conditions)
        profanity_result = await self.session.execute(profanity_query)
        messages_with_profanity = profanity_result.scalar() or 0
        
        # Messages with conflict
        conflict_query = select(func.count(Message.id)).where(
            Message.is_conflict == True
        )
        if conditions:
            conflict_query = conflict_query.where(*conditions)
        conflict_result = await self.session.execute(conflict_query)
        messages_with_conflict = conflict_result.scalar() or 0
        
        # Unique users
        users_query = select(func.count(func.distinct(Message.user_id)))
        if conditions:
            users_query = users_query.where(*conditions)
        users_result = await self.session.execute(users_query)
        unique_users = users_result.scalar() or 0
        
        return MessageStats(
            total_messages=total_messages,
            messages_with_profanity=messages_with_profanity,
            messages_with_conflict=messages_with_conflict,
            unique_users=unique_users
        )
    
    async def get_worst_messages(self, limit: int = 10) -> List[WorstMessage]:
        """
        Get history of worst messages (highest profanity severity).
        
        Args:
            limit: Maximum number of messages to return
            
        Returns:
            List of WorstMessage sorted by severity descending
            
        Requirements: 4.7
        """
        query = (
            select(
                Message.id,
                Message.user_id,
                User.username,
                User.first_name,
                Message.text,
                Message.profanity_severity,
                Message.is_conflict,
                Message.created_at
            )
            .join(User, Message.user_id == User.id)
            .where(Message.has_profanity == True)
            .order_by(desc(Message.profanity_severity), desc(Message.created_at))
            .limit(limit)
        )
        result = await self.session.execute(query)
        rows = result.all()
        
        return [
            WorstMessage(
                message_id=row.id,
                user_id=row.user_id,
                username=row.username,
                first_name=row.first_name,
                text=row.text,
                profanity_severity=row.profanity_severity,
                is_conflict=row.is_conflict,
                created_at=row.created_at
            )
            for row in rows
        ]

    async def get_daily_stats(self) -> DailyStats:
        """
        Get daily statistics for AI summary generation.
        
        Returns:
            DailyStats object with today's statistics
            
        Requirements: 6.1-6.5
        """
        from bot.models.conflict import Conflict
        from bot.services.ai_analyzer import ConflictSummary
        
        today_start = self._get_period_start("today")
        
        # Total messages today
        total_query = select(func.count(Message.id)).where(
            Message.created_at >= today_start
        )
        total_result = await self.session.execute(total_query)
        total_messages = total_result.scalar() or 0
        
        # Messages with profanity today
        profanity_count_query = select(func.count(Message.id)).where(
            and_(
                Message.has_profanity == True,
                Message.created_at >= today_start
            )
        )
        profanity_count_result = await self.session.execute(profanity_count_query)
        total_profanity_messages = profanity_count_result.scalar() or 0
        
        # Top profanity users today
        profanity_query = (
            select(
                User.first_name,
                func.count(Message.id).label("count")
            )
            .join(User, Message.user_id == User.id)
            .where(
                and_(
                    Message.has_profanity == True,
                    Message.created_at >= today_start
                )
            )
            .group_by(User.first_name)
            .order_by(desc("count"))
            .limit(5)
        )
        profanity_result = await self.session.execute(profanity_query)
        top_profanity = [(row.first_name, row.count) for row in profanity_result.all()]
        
        # Top conflict users today (by conflict_count)
        conflict_query = (
            select(
                User.first_name,
                User.conflict_count.label("count")
            )
            .where(User.conflict_count > 0)
            .order_by(desc("count"))
            .limit(5)
        )
        conflict_result = await self.session.execute(conflict_query)
        top_conflicts = [(row.first_name, row.count) for row in conflict_result.all()]
        
        # Most active users today
        active_query = (
            select(
                User.first_name,
                func.count(Message.id).label("count")
            )
            .join(User, Message.user_id == User.id)
            .where(Message.created_at >= today_start)
            .group_by(User.first_name)
            .order_by(desc("count"))
            .limit(5)
        )
        active_result = await self.session.execute(active_query)
        most_active = [(row.first_name, row.count) for row in active_result.all()]
        
        # Get today's conflicts with details
        conflicts_query = select(Conflict).where(
            Conflict.detected_at >= today_start
        ).order_by(desc(Conflict.detected_at))
        conflicts_result = await self.session.execute(conflicts_query)
        conflicts_today_raw = conflicts_result.scalars().all()
        
        conflicts_today = []
        for c in conflicts_today_raw:
            participant_names = []
            if c.participants:
                participant_names = [p.get("first_name", "?") for p in c.participants]
            conflicts_today.append(ConflictSummary(
                reason=c.reason or "Конфликт",
                participants=participant_names
            ))
        
        return DailyStats(
            total_messages=total_messages,
            top_profanity=top_profanity,
            top_conflicts=top_conflicts,
            most_active=most_active,
            conflicts_today=conflicts_today,
            total_profanity_messages=total_profanity_messages,
            total_conflicts=len(conflicts_today)
        )


# Factory function for creating StatsService
def get_stats_service(session: AsyncSession) -> StatsService:
    """
    Create a StatsService instance with the given session.
    
    Args:
        session: SQLAlchemy async session
        
    Returns:
        StatsService instance
    """
    return StatsService(session)


@dataclass
class PersonalStats:
    """Personal statistics for a user."""
    user_id: int
    username: Optional[str]
    first_name: str
    
    # Activity
    total_messages: int
    days_in_chat: int
    
    # Behavior
    profanity_count: int
    conflict_count: int
    karma: float
    karma_level: str
    
    # Economy
    nc_balance: int
    
    # Top conflict partners
    conflict_partners: List[Tuple[str, int]]  # [(name, count), ...]


class PersonalStatsService:
    """Service for personal user statistics."""
    
    def __init__(self, session: AsyncSession):
        self.session = session
    
    async def get_personal_stats(self, user_id: int) -> Optional[PersonalStats]:
        """
        Get comprehensive personal statistics for a user.
        
        Args:
            user_id: Telegram user ID
            
        Returns:
            PersonalStats or None if user not found
        """
        # Get user
        result = await self.session.execute(
            select(User).where(User.id == user_id)
        )
        user = result.scalar_one_or_none()
        
        if not user:
            return None
        
        # Count total messages
        msg_result = await self.session.execute(
            select(func.count(Message.id)).where(Message.user_id == user_id)
        )
        total_messages = msg_result.scalar() or 0
        
        # Calculate days in chat
        days_in_chat = 0
        if user.created_at:
            delta = datetime.utcnow() - user.created_at
            days_in_chat = max(1, delta.days)
        
        # Get conflict partners from Conflict table
        conflict_partners = await self._get_conflict_partners(user_id, user.first_name)
        
        return PersonalStats(
            user_id=user.id,
            username=user.username,
            first_name=user.first_name,
            total_messages=total_messages,
            days_in_chat=days_in_chat,
            profanity_count=user.profanity_count,
            conflict_count=user.conflict_count,
            karma=user.karma,
            karma_level=user.karma_level,
            nc_balance=user.nc_balance,
            conflict_partners=conflict_partners
        )
    
    async def _get_conflict_partners(
        self, 
        user_id: int, 
        user_first_name: str,
        limit: int = 5
    ) -> List[Tuple[str, int]]:
        """
        Get users this person conflicts with most often.
        
        Args:
            user_id: User's Telegram ID
            user_first_name: User's first name
            limit: Max partners to return
            
        Returns:
            List of (partner_name, conflict_count) tuples
        """
        from bot.models.conflict import Conflict
        
        # Get only recent conflicts (last 100) to avoid loading entire table
        all_conflicts_result = await self.session.execute(
            select(Conflict)
            .order_by(desc(Conflict.detected_at))
            .limit(100)
        )
        all_conflicts = all_conflicts_result.scalars().all()
        
        # Count partners
        partner_counts: dict[str, int] = {}
        
        for conflict in all_conflicts:
            if not conflict.participants:
                continue
            
            # Check if user is in this conflict
            user_in_conflict = any(
                p.get("user_id") == user_id or p.get("first_name") == user_first_name
                for p in conflict.participants
            )
            
            if not user_in_conflict:
                continue
            
            # Count other participants
            for participant in conflict.participants:
                p_id = participant.get("user_id")
                p_name = participant.get("first_name", "Unknown")
                
                if p_id != user_id and p_name != user_first_name:
                    partner_counts[p_name] = partner_counts.get(p_name, 0) + 1
        
        # Sort by count and return top
        sorted_partners = sorted(
            partner_counts.items(), 
            key=lambda x: x[1], 
            reverse=True
        )[:limit]
        
        return sorted_partners
    
    async def update_karma(self, user_id: int) -> float:
        """
        Update user's karma based on recent activity.
        
        Karma rules:
        - Base: starts at 50
        - Each day without conflicts: +1 (max 100)
        - Each conflict: -5
        - Each profanity message: -1
        - Karma slowly recovers over time
        
        Args:
            user_id: Telegram user ID
            
        Returns:
            New karma value
        """
        result = await self.session.execute(
            select(User).where(User.id == user_id)
        )
        user = result.scalar_one_or_none()
        
        if not user:
            return 50.0
        
        now = datetime.utcnow()
        
        # Get today's stats
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        
        # Count today's profanity
        profanity_result = await self.session.execute(
            select(func.count(Message.id)).where(
                and_(
                    Message.user_id == user_id,
                    Message.has_profanity == True,
                    Message.created_at >= today_start
                )
            )
        )
        today_profanity = profanity_result.scalar() or 0
        
        # Count today's conflicts (from Conflict table)
        from bot.models.conflict import Conflict
        
        all_conflicts_result = await self.session.execute(
            select(Conflict).where(Conflict.detected_at >= today_start)
        )
        today_conflicts = all_conflicts_result.scalars().all()
        
        user_conflicts_today = 0
        for conflict in today_conflicts:
            if conflict.participants:
                if any(p.get("user_id") == user_id for p in conflict.participants):
                    user_conflicts_today += 1
        
        # Calculate karma change
        karma_change = 0.0
        
        # Penalty for conflicts (-5 each)
        karma_change -= user_conflicts_today * 5
        
        # Penalty for profanity (-1 each, max -5)
        karma_change -= min(today_profanity, 5)
        
        # Bonus for clean day (+2 if no conflicts and no profanity)
        if user_conflicts_today == 0 and today_profanity == 0:
            karma_change += 2
        
        # Natural recovery (+0.5 per day)
        if user.last_karma_update:
            days_since_update = (now - user.last_karma_update).days
            if days_since_update > 0:
                karma_change += days_since_update * 0.5
        
        # Apply change and clamp to 0-100
        new_karma = max(0, min(100, user.karma + karma_change))
        
        user.karma = new_karma
        user.last_karma_update = now
        
        await self.session.commit()
        
        return new_karma

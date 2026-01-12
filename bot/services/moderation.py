"""Moderation service for managing bans, mutes, and moderators."""

import re
from datetime import datetime, timedelta
from typing import List, Optional

from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from bot.models.moderation import Ban, Mute, Moderator


def parse_duration(text: str) -> Optional[timedelta]:
    """
    Parse duration string to timedelta.
    
    Supported formats:
    - Nd: N days (e.g., "7d" = 7 days)
    - Nh: N hours (e.g., "24h" = 24 hours)
    - Nm: N minutes (e.g., "30m" = 30 minutes)
    
    Args:
        text: Duration string to parse
        
    Returns:
        timedelta if valid format, None otherwise
    """
    if not text:
        return None
    
    text = text.strip().lower()
    
    # Match pattern: number followed by d/h/m
    match = re.match(r'^(\d+)([dhm])$', text)
    if not match:
        return None
    
    value = int(match.group(1))
    unit = match.group(2)
    
    if value <= 0:
        return None
    
    if unit == 'd':
        return timedelta(days=value)
    elif unit == 'h':
        return timedelta(hours=value)
    elif unit == 'm':
        return timedelta(minutes=value)
    
    return None


class ModerationService:
    """Service for managing chat moderation: bans, mutes, and moderators."""
    
    def __init__(self, session: AsyncSession):
        self.session = session
    
    async def ban_user(
        self,
        user_id: int,
        banned_by: int,
        duration: Optional[timedelta] = None,
        reason: Optional[str] = None
    ) -> Ban:
        """
        Ban a user from the chat.
        
        Args:
            user_id: Telegram user ID to ban
            banned_by: Admin/Moderator ID who issued the ban
            duration: Ban duration (None = permanent)
            reason: Optional reason for the ban
            
        Returns:
            Created Ban object
        """
        # Remove any existing ban for this user first
        await self.unban_user(user_id)
        
        expires_at = None
        if duration:
            expires_at = datetime.utcnow() + duration
        
        ban = Ban(
            user_id=user_id,
            banned_by=banned_by,
            reason=reason,
            expires_at=expires_at,
            created_at=datetime.utcnow()
        )
        
        self.session.add(ban)
        await self.session.commit()
        await self.session.refresh(ban)
        
        return ban

    async def unban_user(self, user_id: int) -> bool:
        """
        Remove ban from a user.
        
        Args:
            user_id: Telegram user ID to unban
            
        Returns:
            True if user was unbanned, False if no ban existed
        """
        result = await self.session.execute(
            delete(Ban).where(Ban.user_id == user_id)
        )
        await self.session.commit()
        
        return result.rowcount > 0
    
    async def mute_user(
        self,
        user_id: int,
        muted_by: int,
        duration: timedelta = timedelta(minutes=60)
    ) -> Mute:
        """
        Mute a user in the chat.
        
        Args:
            user_id: Telegram user ID to mute
            muted_by: Admin/Moderator ID who issued the mute
            duration: Mute duration (default: 60 minutes)
            
        Returns:
            Created Mute object
        """
        # Remove any existing mute for this user first
        await self.unmute_user(user_id)
        
        expires_at = datetime.utcnow() + duration
        
        mute = Mute(
            user_id=user_id,
            muted_by=muted_by,
            expires_at=expires_at,
            created_at=datetime.utcnow()
        )
        
        self.session.add(mute)
        await self.session.commit()
        await self.session.refresh(mute)
        
        return mute
    
    async def unmute_user(self, user_id: int) -> bool:
        """
        Remove mute from a user.
        
        Args:
            user_id: Telegram user ID to unmute
            
        Returns:
            True if user was unmuted, False if no mute existed
        """
        result = await self.session.execute(
            delete(Mute).where(Mute.user_id == user_id)
        )
        await self.session.commit()
        
        return result.rowcount > 0
    
    async def add_moderator(self, user_id: int, added_by: int) -> Moderator:
        """
        Add a user as moderator.
        
        Args:
            user_id: Telegram user ID to make moderator
            added_by: Admin ID who added the moderator
            
        Returns:
            Created Moderator object
        """
        # Check if already a moderator
        result = await self.session.execute(
            select(Moderator).where(Moderator.user_id == user_id)
        )
        existing = result.scalar_one_or_none()
        if existing:
            # Return existing moderator
            return existing
        
        moderator = Moderator(
            user_id=user_id,
            added_by=added_by,
            created_at=datetime.utcnow()
        )
        
        self.session.add(moderator)
        await self.session.commit()
        await self.session.refresh(moderator)
        
        return moderator

    async def remove_moderator(self, user_id: int) -> bool:
        """
        Remove moderator status from a user.
        
        Args:
            user_id: Telegram user ID to remove from moderators
            
        Returns:
            True if moderator was removed, False if not a moderator
        """
        result = await self.session.execute(
            delete(Moderator).where(Moderator.user_id == user_id)
        )
        await self.session.commit()
        
        return result.rowcount > 0
    
    async def is_moderator(self, user_id: int) -> bool:
        """
        Check if a user is a moderator.
        
        Args:
            user_id: Telegram user ID to check
            
        Returns:
            True if user is a moderator, False otherwise
        """
        result = await self.session.execute(
            select(Moderator).where(Moderator.user_id == user_id)
        )
        return result.scalar_one_or_none() is not None
    
    async def get_active_bans(self) -> List[Ban]:
        """
        Get all active bans (not expired).
        
        Returns:
            List of active Ban objects
        """
        now = datetime.utcnow()
        result = await self.session.execute(
            select(Ban).where(
                (Ban.expires_at.is_(None)) | (Ban.expires_at > now)
            )
        )
        return list(result.scalars().all())
    
    async def get_active_mutes(self) -> List[Mute]:
        """
        Get all active mutes (not expired).
        
        Returns:
            List of active Mute objects
        """
        now = datetime.utcnow()
        result = await self.session.execute(
            select(Mute).where(Mute.expires_at > now)
        )
        return list(result.scalars().all())
    
    async def check_expired_restrictions(self) -> tuple[List[int], List[int]]:
        """
        Find and remove expired bans and mutes.
        
        This method is intended to be called by a scheduled task.
        
        Returns:
            Tuple of (unbanned_user_ids, unmuted_user_ids)
        """
        now = datetime.utcnow()
        
        # Find expired bans
        expired_bans_result = await self.session.execute(
            select(Ban).where(
                (Ban.expires_at.isnot(None)) & (Ban.expires_at <= now)
            )
        )
        expired_bans = list(expired_bans_result.scalars().all())
        unbanned_ids = [ban.user_id for ban in expired_bans]
        
        # Find expired mutes
        expired_mutes_result = await self.session.execute(
            select(Mute).where(Mute.expires_at <= now)
        )
        expired_mutes = list(expired_mutes_result.scalars().all())
        unmuted_ids = [mute.user_id for mute in expired_mutes]
        
        # Delete expired bans
        if unbanned_ids:
            await self.session.execute(
                delete(Ban).where(
                    (Ban.expires_at.isnot(None)) & (Ban.expires_at <= now)
                )
            )
        
        # Delete expired mutes
        if unmuted_ids:
            await self.session.execute(
                delete(Mute).where(Mute.expires_at <= now)
            )
        
        await self.session.commit()
        
        return unbanned_ids, unmuted_ids
    
    async def get_moderators(self) -> List[Moderator]:
        """
        Get all moderators.
        
        Returns:
            List of Moderator objects
        """
        result = await self.session.execute(select(Moderator))
        return list(result.scalars().all())
    
    async def get_ban(self, user_id: int) -> Optional[Ban]:
        """
        Get active ban for a user.
        
        Args:
            user_id: Telegram user ID
            
        Returns:
            Ban object if user is banned, None otherwise
        """
        now = datetime.utcnow()
        result = await self.session.execute(
            select(Ban).where(
                (Ban.user_id == user_id) &
                ((Ban.expires_at.is_(None)) | (Ban.expires_at > now))
            )
        )
        return result.scalar_one_or_none()
    
    async def get_mute(self, user_id: int) -> Optional[Mute]:
        """
        Get active mute for a user.
        
        Args:
            user_id: Telegram user ID
            
        Returns:
            Mute object if user is muted, None otherwise
        """
        now = datetime.utcnow()
        result = await self.session.execute(
            select(Mute).where(
                (Mute.user_id == user_id) & (Mute.expires_at > now)
            )
        )
        return result.scalar_one_or_none()

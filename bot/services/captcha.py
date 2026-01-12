"""Captcha service for verifying new chat members."""

import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import List, Optional

from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from bot.models.captcha import PendingCaptcha
from bot.models.user import User


@dataclass
class CaptchaData:
    """Data class for captcha information."""
    question: str
    correct_answer: int
    options: List[int]
    expires_at: datetime


class CaptchaService:
    """Service for managing captcha verification for new chat members."""
    
    CAPTCHA_TIMEOUT_MINUTES = 5
    
    def __init__(self, session: AsyncSession):
        self.session = session
    
    async def create_captcha(self, user_id: int, message_id: int) -> CaptchaData:
        """
        Create a new captcha for a user.
        
        Generates a simple math problem (addition) with 4 answer options.
        
        Args:
            user_id: Telegram user ID
            message_id: ID of the captcha message to delete later
            
        Returns:
            CaptchaData with question, correct answer, options, and expiration
            
        Requirements: 14.3
        """
        # Generate math problem
        a = random.randint(1, 10)
        b = random.randint(1, 10)
        correct = a + b
        
        # Generate 4 answer options (including correct one)
        options = [correct]
        while len(options) < 4:
            wrong = random.randint(2, 20)
            if wrong not in options:
                options.append(wrong)
        random.shuffle(options)
        
        expires_at = datetime.utcnow() + timedelta(minutes=self.CAPTCHA_TIMEOUT_MINUTES)
        
        # Remove any existing captcha for this user
        await self.session.execute(
            delete(PendingCaptcha).where(PendingCaptcha.user_id == user_id)
        )
        
        # Save new captcha to database
        pending = PendingCaptcha(
            user_id=user_id,
            correct_answer=correct,
            message_id=message_id,
            expires_at=expires_at
        )
        self.session.add(pending)
        await self.session.commit()
        
        return CaptchaData(
            question=f"{a} + {b} = ?",
            correct_answer=correct,
            options=options,
            expires_at=expires_at
        )

    async def verify_answer(self, user_id: int, answer: int) -> bool:
        """
        Verify a user's captcha answer.
        
        Args:
            user_id: Telegram user ID
            answer: User's selected answer
            
        Returns:
            True if answer is correct, False otherwise
            
        Requirements: 14.4, 14.5
        """
        result = await self.session.execute(
            select(PendingCaptcha).where(PendingCaptcha.user_id == user_id)
        )
        pending = result.scalar_one_or_none()
        
        if not pending:
            return False
        
        return pending.correct_answer == answer
    
    async def get_pending_captcha(self, user_id: int) -> Optional[PendingCaptcha]:
        """
        Get pending captcha for a user.
        
        Args:
            user_id: Telegram user ID
            
        Returns:
            PendingCaptcha if exists, None otherwise
        """
        result = await self.session.execute(
            select(PendingCaptcha).where(PendingCaptcha.user_id == user_id)
        )
        return result.scalar_one_or_none()
    
    async def remove_captcha(self, user_id: int) -> Optional[int]:
        """
        Remove captcha for a user after successful verification.
        
        Args:
            user_id: Telegram user ID
            
        Returns:
            Message ID of the captcha message to delete, or None
        """
        result = await self.session.execute(
            select(PendingCaptcha).where(PendingCaptcha.user_id == user_id)
        )
        pending = result.scalar_one_or_none()
        
        if pending:
            message_id = pending.message_id
            await self.session.execute(
                delete(PendingCaptcha).where(PendingCaptcha.user_id == user_id)
            )
            await self.session.commit()
            return message_id
        
        return None
    
    async def cleanup_expired(self) -> List[int]:
        """
        Find and remove expired captchas.
        
        This method is intended to be called by a scheduled task.
        Users with expired captchas should be kicked from the chat.
        
        Returns:
            List of user IDs whose captchas have expired (to be kicked)
            
        Requirements: 14.6
        """
        now = datetime.utcnow()
        
        # Find expired captchas
        result = await self.session.execute(
            select(PendingCaptcha).where(PendingCaptcha.expires_at <= now)
        )
        expired = list(result.scalars().all())
        expired_user_ids = [captcha.user_id for captcha in expired]
        
        # Delete expired captchas
        if expired_user_ids:
            await self.session.execute(
                delete(PendingCaptcha).where(PendingCaptcha.expires_at <= now)
            )
            await self.session.commit()
        
        return expired_user_ids

    async def should_show_captcha(self, user_id: int) -> bool:
        """
        Check if captcha should be shown to a user.
        
        Captcha is NOT shown to users who are already verified
        (were in chat before bot launch or already passed captcha).
        
        Args:
            user_id: Telegram user ID
            
        Returns:
            True if captcha should be shown, False otherwise
            
        Requirements: 14.9, 14.10
        """
        result = await self.session.execute(
            select(User).where(User.id == user_id)
        )
        user = result.scalar_one_or_none()
        
        # Show captcha if user doesn't exist or is not verified
        return user is None or not user.is_verified
    
    async def auto_verify_existing_member(self, user_id: int, username: Optional[str] = None, first_name: str = "User") -> bool:
        """
        Automatically verify an existing chat member on their first message.
        
        This is called when a user sends their first message after bot start.
        If the user doesn't exist in DB, they are created and marked as verified.
        If the user exists but is not verified, they are marked as verified.
        
        Args:
            user_id: Telegram user ID
            username: Telegram username (optional)
            first_name: User's first name
            
        Returns:
            True if user was auto-verified, False if already verified
            
        Requirements: 14.9, 14.10
        """
        result = await self.session.execute(
            select(User).where(User.id == user_id)
        )
        user = result.scalar_one_or_none()
        
        if user is None:
            # Create new user as verified (existing member)
            user = User(
                id=user_id,
                username=username,
                first_name=first_name,
                is_verified=True,
                created_at=datetime.utcnow()
            )
            self.session.add(user)
            await self.session.commit()
            return True
        
        if not user.is_verified:
            # Mark existing user as verified
            user.is_verified = True
            await self.session.commit()
            return True
        
        return False
    
    async def mark_user_verified(self, user_id: int, username: Optional[str] = None, first_name: str = "User") -> None:
        """
        Mark a user as verified after passing captcha.
        
        Args:
            user_id: Telegram user ID
            username: Telegram username (optional)
            first_name: User's first name
            
        Requirements: 14.4, 14.7
        """
        result = await self.session.execute(
            select(User).where(User.id == user_id)
        )
        user = result.scalar_one_or_none()
        
        if user is None:
            # Create new user as verified
            user = User(
                id=user_id,
                username=username,
                first_name=first_name,
                is_verified=True,
                created_at=datetime.utcnow()
            )
            self.session.add(user)
        else:
            user.is_verified = True
        
        await self.session.commit()
    
    async def has_pending_captcha(self, user_id: int) -> bool:
        """
        Check if user has a pending captcha.
        
        Args:
            user_id: Telegram user ID
            
        Returns:
            True if user has pending captcha, False otherwise
        """
        result = await self.session.execute(
            select(PendingCaptcha).where(PendingCaptcha.user_id == user_id)
        )
        return result.scalar_one_or_none() is not None

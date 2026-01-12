from datetime import datetime
from typing import Optional

from sqlalchemy import BigInteger, Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from bot.models.base import Base


class Ban(Base):
    """Ban model for storing user bans."""
    
    __tablename__ = "bans"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"))
    banned_by: Mapped[int] = mapped_column(BigInteger)  # Admin/Mod ID
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)  # None = permanent
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Mute(Base):
    """Mute model for storing user mutes."""
    
    __tablename__ = "mutes"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"))
    muted_by: Mapped[int] = mapped_column(BigInteger)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Moderator(Base):
    """Moderator model for storing chat moderators."""
    
    __tablename__ = "moderators"
    
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    added_by: Mapped[int] = mapped_column(BigInteger)  # Admin ID
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

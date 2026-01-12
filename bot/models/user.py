from datetime import datetime
from typing import Optional

from sqlalchemy import BigInteger, String, Integer, Boolean, DateTime, Float
from sqlalchemy.orm import Mapped, mapped_column

from bot.models.base import Base


class User(Base):
    """User model for storing chat members data."""
    
    __tablename__ = "users"
    
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)  # Telegram user ID
    username: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    first_name: Mapped[str] = mapped_column(String(255))
    nc_balance: Mapped[int] = mapped_column(Integer, default=0)
    last_daily_claim: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    profanity_count: Mapped[int] = mapped_column(Integer, default=0)
    conflict_count: Mapped[int] = mapped_column(Integer, default=0)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    
    # Karma system (0-100, starts at 50)
    karma: Mapped[float] = mapped_column(Float, default=50.0)
    last_karma_update: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    
    @property
    def karma_level(self) -> str:
        """Get karma level description."""
        if self.karma >= 80:
            return "😇 Святой"
        elif self.karma >= 60:
            return "😊 Добряк"
        elif self.karma >= 40:
            return "😐 Нейтрал"
        elif self.karma >= 20:
            return "😈 Токсик"
        else:
            return "👿 Адский токсик"
    
    @property
    def karma_emoji(self) -> str:
        """Get karma emoji based on level."""
        if self.karma >= 80:
            return "😇"
        elif self.karma >= 60:
            return "😊"
        elif self.karma >= 40:
            return "😐"
        elif self.karma >= 20:
            return "😈"
        else:
            return "👿"

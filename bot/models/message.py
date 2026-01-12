from datetime import datetime

from sqlalchemy import BigInteger, Integer, String, Text, Boolean, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from bot.models.base import Base


class Message(Base):
    """Message model for storing chat messages metadata."""
    
    __tablename__ = "messages"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"))
    text: Mapped[str] = mapped_column(Text)
    has_profanity: Mapped[bool] = mapped_column(Boolean, default=False)
    profanity_severity: Mapped[int] = mapped_column(Integer, default=0)  # 1-5
    is_conflict: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

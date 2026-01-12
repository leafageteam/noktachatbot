from datetime import datetime

from sqlalchemy import BigInteger, Integer, DateTime
from sqlalchemy.orm import Mapped, mapped_column

from bot.models.base import Base


class PendingCaptcha(Base):
    """Pending captcha model for new user verification."""
    
    __tablename__ = "pending_captchas"
    
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    correct_answer: Mapped[int] = mapped_column(Integer)
    message_id: Mapped[int] = mapped_column(BigInteger)  # Captcha message to delete
    expires_at: Mapped[datetime] = mapped_column(DateTime)

from datetime import datetime
from typing import Optional

from sqlalchemy import BigInteger, Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from bot.models.base import Base


class Promocode(Base):
    """Promocode model for NC rewards."""
    
    __tablename__ = "promocodes"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(50), unique=True)
    nc_amount: Mapped[int] = mapped_column(Integer)
    max_uses: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # None = unlimited
    current_uses: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class PromocodeUsage(Base):
    """Promocode usage tracking."""
    
    __tablename__ = "promocode_usages"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    promocode_id: Mapped[int] = mapped_column(Integer, ForeignKey("promocodes.id"))
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"))
    used_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class GameChallenge(Base):
    """Game challenge model for RPS and Dice games."""
    
    __tablename__ = "game_challenges"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    game_type: Mapped[str] = mapped_column(String(10))  # "rps" | "dice"
    challenger_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"))
    challenger_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)  # Display name
    bet_amount: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | accepted | completed | expired
    opponent_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    opponent_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)  # Display name
    winner_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Giveaway(Base):
    """Giveaway model for community prizes."""
    
    __tablename__ = "giveaways"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    prize_type: Mapped[str] = mapped_column(String(10))  # "nc" | "custom"
    prize_amount: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # NC amount if prize_type == "nc"
    prize_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # Custom prize description
    winner_count: Mapped[int] = mapped_column(Integer)
    distribution_mode: Mapped[str] = mapped_column(String(20), default="equal")  # equal | places | custom
    custom_prizes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON array of prizes per place
    message_id: Mapped[int] = mapped_column(BigInteger)  # Announcement message in chat
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | completed | cancelled
    ends_at: Mapped[datetime] = mapped_column(DateTime)
    created_by: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class GiveawayParticipant(Base):
    """Giveaway participant tracking."""
    
    __tablename__ = "giveaway_participants"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    giveaway_id: Mapped[int] = mapped_column(Integer, ForeignKey("giveaways.id"))
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"))
    joined_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class GiveawayWinner(Base):
    """Giveaway winner tracking."""
    
    __tablename__ = "giveaway_winners"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    giveaway_id: Mapped[int] = mapped_column(Integer, ForeignKey("giveaways.id"))
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"))
    prize_delivered: Mapped[bool] = mapped_column(default=False)  # For custom prizes

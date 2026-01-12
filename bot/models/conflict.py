"""Conflict model for storing detected conflicts."""

from datetime import datetime
from typing import Optional

from sqlalchemy import Column, Integer, String, DateTime, Text, JSON
from sqlalchemy.orm import relationship

from bot.models.base import Base


class Conflict(Base):
    """
    Model for storing detected conflicts in chat.
    
    Stores conflict details including participants, reason, and context.
    """
    __tablename__ = "conflicts"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    
    # Conflict details
    reason = Column(Text, nullable=False)  # AI-generated reason/summary
    participants = Column(JSON, nullable=False)  # List of {user_id, first_name, username}
    
    # Context
    message_count = Column(Integer, default=0)  # Number of messages in conflict
    sample_messages = Column(JSON, nullable=True)  # Sample messages from conflict
    
    # Timestamps
    started_at = Column(DateTime, default=datetime.utcnow)  # When conflict started
    detected_at = Column(DateTime, default=datetime.utcnow)  # When AI detected it
    
    def __repr__(self):
        return f"<Conflict(id={self.id}, participants={len(self.participants)}, reason={self.reason[:50]}...)>"
    
    @property
    def participant_names(self) -> list[str]:
        """Get list of participant names."""
        return [p.get("first_name", "Unknown") for p in self.participants]
    
    @property
    def participant_ids(self) -> list[int]:
        """Get list of participant user IDs."""
        return [p.get("user_id") for p in self.participants if p.get("user_id")]

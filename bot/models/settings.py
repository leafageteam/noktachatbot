"""Bot settings model for feature toggles."""

from sqlalchemy import Integer, String, Boolean
from sqlalchemy.orm import Mapped, mapped_column

from bot.models.base import Base


class BotSettings(Base):
    """Bot settings model for enabling/disabling features."""
    
    __tablename__ = "bot_settings"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(50), unique=True)
    value: Mapped[bool] = mapped_column(Boolean, default=True)
    description: Mapped[str] = mapped_column(String(200), nullable=True)


# Default settings keys
SETTINGS_KEYS = {
    "captcha_enabled": "Капча для новых участников",
    "games_enabled": "Игры (/game, /duel)",
    "stats_enabled": "Статистика (/stats, /top, /me)",
    "giveaways_enabled": "Розыгрыши",
    "promocodes_enabled": "Промокоды",
    "ai_analysis_enabled": "AI анализ сообщений",
    "profanity_filter_enabled": "Фильтр мата",
    "conflict_detection_enabled": "Детекция конфликтов",
}

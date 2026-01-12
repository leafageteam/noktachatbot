"""Settings service for managing bot feature toggles."""

from typing import Dict, Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from bot.models.settings import BotSettings, SETTINGS_KEYS


class SettingsService:
    """Service for managing bot settings."""
    
    # Cache for settings to avoid DB queries on every check
    _cache: Dict[str, bool] = {}
    _initialized: bool = False
    
    def __init__(self, session: AsyncSession):
        self.session = session
    
    async def init_default_settings(self) -> None:
        """Initialize default settings if they don't exist."""
        for key, description in SETTINGS_KEYS.items():
            result = await self.session.execute(
                select(BotSettings).where(BotSettings.key == key)
            )
            if not result.scalar_one_or_none():
                setting = BotSettings(
                    key=key,
                    value=True,  # All features enabled by default
                    description=description
                )
                self.session.add(setting)
        
        await self.session.commit()
        await self._refresh_cache()
    
    async def _refresh_cache(self) -> None:
        """Refresh the settings cache from database."""
        result = await self.session.execute(select(BotSettings))
        settings = result.scalars().all()
        
        SettingsService._cache = {s.key: s.value for s in settings}
        SettingsService._initialized = True
    
    async def get_setting(self, key: str) -> bool:
        """
        Get a setting value.
        
        Args:
            key: Setting key
            
        Returns:
            Setting value (True if enabled, False if disabled)
        """
        if not SettingsService._initialized:
            await self._refresh_cache()
        
        return SettingsService._cache.get(key, True)
    
    async def set_setting(self, key: str, value: bool) -> bool:
        """
        Set a setting value.
        
        Args:
            key: Setting key
            value: New value
            
        Returns:
            True if successful
        """
        result = await self.session.execute(
            select(BotSettings).where(BotSettings.key == key)
        )
        setting = result.scalar_one_or_none()
        
        if setting:
            setting.value = value
            await self.session.commit()
            SettingsService._cache[key] = value
            return True
        
        return False
    
    async def toggle_setting(self, key: str) -> Optional[bool]:
        """
        Toggle a setting value.
        
        Args:
            key: Setting key
            
        Returns:
            New value after toggle, or None if setting not found
        """
        result = await self.session.execute(
            select(BotSettings).where(BotSettings.key == key)
        )
        setting = result.scalar_one_or_none()
        
        if setting:
            setting.value = not setting.value
            await self.session.commit()
            SettingsService._cache[key] = setting.value
            return setting.value
        
        return None
    
    async def get_all_settings(self) -> Dict[str, tuple]:
        """
        Get all settings with their descriptions.
        
        Returns:
            Dict of {key: (value, description)}
        """
        result = await self.session.execute(select(BotSettings))
        settings = result.scalars().all()
        
        return {s.key: (s.value, s.description) for s in settings}
    
    @classmethod
    def is_enabled(cls, key: str) -> bool:
        """
        Quick check if a feature is enabled (uses cache).
        
        Args:
            key: Setting key
            
        Returns:
            True if enabled (defaults to True if not in cache)
        """
        return cls._cache.get(key, True)


# Convenience functions for quick checks
def is_captcha_enabled() -> bool:
    return SettingsService.is_enabled("captcha_enabled")

def is_games_enabled() -> bool:
    return SettingsService.is_enabled("games_enabled")

def is_stats_enabled() -> bool:
    return SettingsService.is_enabled("stats_enabled")

def is_giveaways_enabled() -> bool:
    return SettingsService.is_enabled("giveaways_enabled")

def is_promocodes_enabled() -> bool:
    return SettingsService.is_enabled("promocodes_enabled")

def is_ai_analysis_enabled() -> bool:
    return SettingsService.is_enabled("ai_analysis_enabled")

def is_profanity_filter_enabled() -> bool:
    return SettingsService.is_enabled("profanity_filter_enabled")

def is_conflict_detection_enabled() -> bool:
    return SettingsService.is_enabled("conflict_detection_enabled")

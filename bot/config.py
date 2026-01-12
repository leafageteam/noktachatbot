from pydantic_settings import BaseSettings
from pydantic import field_validator
from typing import List


class Settings(BaseSettings):
    """Bot configuration loaded from environment variables."""
    
    BOT_TOKEN: str
    CHAT_ID: int
    ADMIN_IDS: str  # Comma-separated string, parsed to list
    GEMINI_API_KEY: str
    DATABASE_URL: str = "sqlite+aiosqlite:///nokta.db"
    
    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
    }
    
    @property
    def admin_ids_list(self) -> List[int]:
        """Parse ADMIN_IDS string to list of integers."""
        if not self.ADMIN_IDS:
            return []
        return [int(id.strip()) for id in self.ADMIN_IDS.split(",") if id.strip()]


settings = Settings()

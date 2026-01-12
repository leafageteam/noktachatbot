from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy import text

from bot.config import settings


class Base(DeclarativeBase):
    """Base class for all database models."""
    pass


# Create async engine
engine = create_async_engine(settings.DATABASE_URL, echo=False)

# Create async session factory
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def init_db():
    """Initialize database and create all tables."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    
    # Run migrations for existing tables
    await run_migrations()


async def run_migrations():
    """Run database migrations for adding new columns to existing tables."""
    async with engine.begin() as conn:
        # Add challenger_name and opponent_name columns to game_challenges if they don't exist
        try:
            await conn.execute(text(
                "ALTER TABLE game_challenges ADD COLUMN challenger_name VARCHAR(100)"
            ))
        except Exception:
            pass  # Column already exists
        
        try:
            await conn.execute(text(
                "ALTER TABLE game_challenges ADD COLUMN opponent_name VARCHAR(100)"
            ))
        except Exception:
            pass  # Column already exists
        
        # Add distribution_mode and custom_prizes columns to giveaways if they don't exist
        try:
            await conn.execute(text(
                "ALTER TABLE giveaways ADD COLUMN distribution_mode VARCHAR(20) DEFAULT 'equal'"
            ))
        except Exception:
            pass  # Column already exists
        
        try:
            await conn.execute(text(
                "ALTER TABLE giveaways ADD COLUMN custom_prizes TEXT"
            ))
        except Exception:
            pass  # Column already exists


async def get_session() -> AsyncSession:
    """Get a new database session."""
    async with async_session() as session:
        yield session

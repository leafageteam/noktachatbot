"""AI Analyzer Service using Google Gemini for message analysis."""

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional, Dict
from collections import deque

from google import genai
from google.genai import types

from bot.config import settings

logger = logging.getLogger(__name__)


# Russian profanity keywords (base forms and common variations)
# This is a basic list - can be extended
PROFANITY_KEYWORDS = {
    # Level 1-2 (mild)
    'блин', 'блять', 'бля', 'блядь', 'нах', 'нахуй', 'нахер', 'хер', 'херня',
    'жопа', 'жопу', 'жопой', 'срать', 'срал', 'дерьмо', 'говно', 'говна',
    'засранец', 'засранка', 'мудак', 'мудила', 'придурок', 'дебил', 'идиот',
    'тупой', 'тупица', 'дурак', 'дура', 'козёл', 'козел', 'сука', 'суки',
    # Level 3-4 (moderate)  
    'ебать', 'ебал', 'ебёт', 'ебут', 'ебаный', 'ебанный', 'ебануться',
    'ёб', 'еб', 'ёбаный', 'ебанутый', 'уёбок', 'уебок', 'уёбище',
    'пизда', 'пиздец', 'пиздёж', 'пиздеж', 'пиздато', 'пиздатый',
    'хуй', 'хуя', 'хуйня', 'хуёвый', 'хуевый', 'хуйло', 'хуесос',
    'залупа', 'член', 'членом',
    # Level 5 (severe)
    'пидор', 'пидорас', 'пидар', 'педик', 'гандон', 'гондон',
    'шлюха', 'проститутка', 'блядина', 'ёбарь', 'ебарь',
}

# Patterns for detecting obfuscated profanity (e.g., х*й, п***а)
PROFANITY_PATTERNS = [
    r'[хx][уy][йиеёя]',  # хуй variations
    r'[пp][иi][зz][дd]',  # пизд variations
    r'[еe][бb][аa]',  # еба variations
    r'[бb][лl][яa]',  # бля variations
    r'[сc][уy][кk][аa]',  # сука variations
    r'[мm][уy][дd][аa]',  # муда variations
]

# Severity mapping for keywords
SEVERITY_MAP = {
    1: {'блин', 'тупой', 'дурак', 'дура', 'придурок'},
    2: {'жопа', 'срать', 'дерьмо', 'говно', 'козёл', 'козел', 'идиот', 'дебил'},
    3: {'сука', 'мудак', 'мудила', 'хер', 'херня', 'нахер', 'засранец'},
    4: {'блять', 'бля', 'блядь', 'нахуй', 'ебать', 'ебал', 'пизда', 'пиздец', 'хуй', 'хуйня'},
    5: {'пидор', 'пидорас', 'гандон', 'шлюха', 'уёбок', 'хуесос', 'ёбаный'},
}


@dataclass
class MessageAnalysis:
    """Result of AI message analysis."""
    has_profanity: bool
    severity: int  # 1-5, 0 if no profanity
    is_conflict: bool
    
    @classmethod
    def parse(cls, response_text: str) -> "MessageAnalysis":
        """Parse AI response into MessageAnalysis object."""
        try:
            text = response_text.strip()
            if "```json" in text:
                text = text.split("```json")[1].split("```")[0].strip()
            elif "```" in text:
                text = text.split("```")[1].split("```")[0].strip()
            
            data = json.loads(text)
            return cls(
                has_profanity=bool(data.get("has_profanity", False)),
                severity=int(data.get("severity", 0)),
                is_conflict=bool(data.get("is_conflict", False))
            )
        except (json.JSONDecodeError, KeyError, ValueError) as e:
            logger.warning(f"Failed to parse AI response: {e}")
            return cls(has_profanity=False, severity=0, is_conflict=False)
    
    @classmethod
    def empty(cls) -> "MessageAnalysis":
        """Return empty analysis (no profanity, no conflict)."""
        return cls(has_profanity=False, severity=0, is_conflict=False)


@dataclass
class PendingMessage:
    """Message pending conflict analysis."""
    user_id: int
    username: Optional[str]
    first_name: str
    text: str
    timestamp: datetime = field(default_factory=datetime.utcnow)


@dataclass
class ConflictResult:
    """Result of conflict analysis."""
    has_conflict: bool
    reason: str  # AI-generated reason/summary
    participants: List[Dict]  # [{user_id, first_name, username}, ...]
    sample_messages: List[str]  # Sample messages from conflict


@dataclass
class ConflictSummary:
    """Summary of a conflict for daily report."""
    reason: str
    participants: List[str]  # participant names


@dataclass
class DailyStats:
    """Daily statistics for summary generation."""
    total_messages: int
    top_profanity: List[tuple]
    top_conflicts: List[tuple]
    most_active: List[tuple]
    conflicts_today: List[ConflictSummary]  # List of conflicts with details
    total_profanity_messages: int  # Total messages with profanity
    total_conflicts: int  # Total number of conflicts


class LocalProfanityFilter:
    """Fast local profanity detection without API calls."""
    
    def __init__(self):
        # Compile patterns for faster matching
        self.patterns = [re.compile(p, re.IGNORECASE) for p in PROFANITY_PATTERNS]
    
    def check(self, text: str) -> tuple[bool, int]:
        """
        Check text for profanity using local keywords.
        
        Returns:
            Tuple of (has_profanity, severity)
        """
        if not text:
            return False, 0
        
        text_lower = text.lower()
        words = re.findall(r'[а-яёa-z]+', text_lower)
        
        max_severity = 0
        has_profanity = False
        
        # Check exact keyword matches
        for word in words:
            if word in PROFANITY_KEYWORDS:
                has_profanity = True
                # Find severity
                for severity, keywords in SEVERITY_MAP.items():
                    if word in keywords:
                        max_severity = max(max_severity, severity)
                        break
                else:
                    max_severity = max(max_severity, 3)  # Default severity
        
        # Check patterns for obfuscated profanity
        if not has_profanity:
            for pattern in self.patterns:
                if pattern.search(text_lower):
                    has_profanity = True
                    max_severity = max(max_severity, 3)
                    break
        
        return has_profanity, max_severity


class AIAnalyzerService:
    """Service for AI-powered message analysis using Google Gemini."""
    
    def __init__(self, api_key: str = None):
        self.api_key = api_key or settings.GEMINI_API_KEY
        self.client = genai.Client(api_key=self.api_key)
        self.local_filter = LocalProfanityFilter()
        
        # Queue for pending conflict analysis (max 100 messages)
        self.pending_messages: deque[PendingMessage] = deque(maxlen=100)
    
    def analyze_message_local(self, text: str) -> MessageAnalysis:
        """
        Analyze message locally without API call.
        Only detects profanity, not conflicts.
        
        Args:
            text: Message text to analyze
            
        Returns:
            MessageAnalysis with profanity detection (is_conflict always False)
        """
        if not text or not text.strip():
            return MessageAnalysis.empty()
        
        has_profanity, severity = self.local_filter.check(text)
        return MessageAnalysis(
            has_profanity=has_profanity,
            severity=severity,
            is_conflict=False  # Local filter doesn't detect conflicts
        )
    
    def queue_for_conflict_analysis(
        self,
        user_id: int,
        username: Optional[str],
        first_name: str,
        text: str
    ) -> None:
        """
        Add message to queue for batch conflict analysis.
        
        Args:
            user_id: Telegram user ID
            username: Telegram username
            first_name: User's first name
            text: Message text
        """
        self.pending_messages.append(PendingMessage(
            user_id=user_id,
            username=username,
            first_name=first_name,
            text=text
        ))
    
    async def analyze_conflicts_batch(self) -> Optional[ConflictResult]:
        """
        Analyze queued messages for conflicts using Gemini.
        Called periodically (e.g., every 30 minutes).
        
        Returns:
            ConflictResult if conflict detected, None otherwise
        """
        if not self.pending_messages:
            return None
        
        # Get all pending messages and clear queue
        messages = list(self.pending_messages)
        self.pending_messages.clear()
        
        if len(messages) < 3:
            # Not enough messages to detect conflicts
            return None
        
        try:
            # Format messages for analysis
            messages_for_analysis = messages[-50:]  # Analyze last 50 messages max
            messages_text = "\n".join([
                f"[{m.first_name}]: {m.text[:200]}"
                for m in messages_for_analysis
            ])
            
            prompt = f"""Проанализируй переписку из чата и определи, есть ли конфликты или ссоры.
Конфликт - это когда участники агрессивно спорят, оскорбляют друг друга, или ведут себя враждебно.

Переписка:
{messages_text}

Ответь в JSON формате:
{{
  "has_conflict": true/false,
  "reason": "краткое описание причины конфликта (1-2 предложения)",
  "participants": ["имя1", "имя2"]
}}

Если конфликта нет:
{{"has_conflict": false, "reason": "", "participants": []}}"""

            response = await self.client.aio.models.generate_content(
                model="gemini-2.0-flash-lite",
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.1,
                    max_output_tokens=300
                )
            )
            
            if not response or not response.text:
                return None
            
            # Parse response
            text = response.text.strip()
            if "```json" in text:
                text = text.split("```json")[1].split("```")[0].strip()
            elif "```" in text:
                text = text.split("```")[1].split("```")[0].strip()
            
            data = json.loads(text)
            
            if not data.get("has_conflict"):
                return None
            
            # Map participant names to full user info
            participant_names = set(data.get("participants", []))
            participants = []
            sample_msgs = []
            
            for msg in messages_for_analysis:
                if msg.first_name in participant_names:
                    # Add participant info (avoid duplicates)
                    if not any(p["user_id"] == msg.user_id for p in participants):
                        participants.append({
                            "user_id": msg.user_id,
                            "first_name": msg.first_name,
                            "username": msg.username
                        })
                    # Add sample message
                    if len(sample_msgs) < 5:
                        sample_msgs.append(f"[{msg.first_name}]: {msg.text[:100]}")
            
            reason = data.get("reason", "Конфликт в чате")
            
            logger.info(f"Conflict detected: {reason}, participants: {participant_names}")
            
            return ConflictResult(
                has_conflict=True,
                reason=reason,
                participants=participants,
                sample_messages=sample_msgs
            )
            
        except Exception as e:
            logger.error(f"Error analyzing conflicts batch: {e}")
            return None
    
    async def analyze_message(self, text: str) -> MessageAnalysis:
        """
        Legacy method - now uses local filter only.
        For conflict detection, use queue_for_conflict_analysis + analyze_conflicts_batch.
        """
        return self.analyze_message_local(text)
    
    async def generate_daily_summary(
        self, 
        messages_count: int,
        stats: DailyStats
    ) -> str:
        """Generate entertaining daily summary of chat activity."""
        model = "gemini-2.0-flash" if messages_count > 500 else "gemini-2.0-flash-lite"
        
        try:
            top_profanity_str = ", ".join(
                [f"{name}: {count}" for name, count in stats.top_profanity[:5]]
            ) or "никто не матерился"
            
            most_active_str = ", ".join(
                [f"{name}: {count} сообщений" for name, count in stats.most_active[:5]]
            ) or "чат был пуст"
            
            # Format conflicts
            conflicts_str = ""
            if stats.conflicts_today:
                conflicts_list = []
                for c in stats.conflicts_today[:5]:
                    participants = " vs ".join(c.participants[:2]) if c.participants else "неизвестно"
                    conflicts_list.append(f"• {participants}: {c.reason}")
                conflicts_str = "\n".join(conflicts_list)
            else:
                conflicts_str = "Конфликтов не было"
            
            prompt = f"""Сгенерируй весёлую и ироничную сводку дня для русскоязычного чата.
Используй юмор, но не будь грубым. Используй эмодзи.

Статистика за день:
- Всего сообщений: {stats.total_messages}
- Сообщений с матом: {stats.total_profanity_messages}
- Конфликтов: {stats.total_conflicts}
- Топ матерщинников: {top_profanity_str}
- Самые активные: {most_active_str}

Конфликты дня:
{conflicts_str}

Напиши сводку в развлекательном стиле, как будто ты ведущий шоу.
Обязательно упомяни:
1. Общую активность чата
2. Кто больше всех матерился (если были)
3. Какие конфликты произошли и между кем (если были)
4. Кто был самым активным

Формат: 4-6 предложений, с юмором и иронией."""

            response = await self.client.aio.models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.8,
                    max_output_tokens=600
                )
            )
            
            if response and response.text:
                # Build full summary with stats
                summary = f"📊 <b>Сводка дня</b>\n\n"
                summary += response.text + "\n\n"
                summary += f"━━━━━━━━━━━━━━━\n"
                summary += f"📝 Сообщений: <b>{stats.total_messages}</b>\n"
                summary += f"🤬 С матом: <b>{stats.total_profanity_messages}</b>\n"
                summary += f"⚔️ Конфликтов: <b>{stats.total_conflicts}</b>\n"
                
                if stats.most_active:
                    summary += f"👑 Самый активный: <b>{stats.most_active[0][0]}</b> ({stats.most_active[0][1]} сообщ.)\n"
                
                if stats.top_profanity:
                    summary += f"😈 Главный матерщинник: <b>{stats.top_profanity[0][0]}</b> ({stats.top_profanity[0][1]} матов)\n"
                
                return summary
            
            return self._generate_fallback_summary(stats)
            
        except Exception as e:
            logger.error(f"Error generating daily summary: {e}")
            return self._generate_fallback_summary(stats)
    
    def _generate_fallback_summary(self, stats: DailyStats) -> str:
        """Generate simple fallback summary if AI fails."""
        summary = (
            f"📊 <b>Сводка дня</b>\n\n"
            f"📝 Сообщений: <b>{stats.total_messages}</b>\n"
            f"🤬 С матом: <b>{stats.total_profanity_messages}</b>\n"
            f"⚔️ Конфликтов: <b>{stats.total_conflicts}</b>\n"
        )
        
        if stats.most_active:
            summary += f"👑 Самый активный: <b>{stats.most_active[0][0]}</b>\n"
        
        if stats.top_profanity:
            summary += f"😈 Главный матерщинник: <b>{stats.top_profanity[0][0]}</b>\n"
        
        if stats.conflicts_today:
            summary += f"\n⚔️ <b>Конфликты:</b>\n"
            for c in stats.conflicts_today[:3]:
                participants = " vs ".join(c.participants[:2]) if c.participants else "?"
                summary += f"• {participants}: {c.reason}\n"
        
        return summary


# Global instance
_ai_analyzer: Optional[AIAnalyzerService] = None


def get_ai_analyzer() -> AIAnalyzerService:
    """Get or create global AI analyzer instance."""
    global _ai_analyzer
    if _ai_analyzer is None:
        _ai_analyzer = AIAnalyzerService()
    return _ai_analyzer

"""Giveaway service for managing community giveaways and prizes."""

import random
from datetime import datetime, timedelta
from typing import List, Optional, Tuple

from sqlalchemy import select, delete, and_
from sqlalchemy.ext.asyncio import AsyncSession

from bot.models.game import Giveaway, GiveawayParticipant, GiveawayWinner
from bot.models.user import User


class GiveawayService:
    """Service for managing giveaways: creation, participation, winner selection."""
    
    def __init__(self, session: AsyncSession):
        self.session = session
    
    async def create_giveaway(
        self,
        prize_type: str,
        prize_amount: Optional[int],
        prize_description: Optional[str],
        winner_count: int,
        duration_days: int,
        created_by: int,
        message_id: int,
        distribution_mode: str = "equal",
        custom_prizes: Optional[List] = None
    ) -> Giveaway:
        """
        Create a new giveaway.
        
        Args:
            prize_type: "nc" for Nokta Credits or "custom" for custom prize
            prize_amount: NC amount if prize_type == "nc"
            prize_description: Custom prize description if prize_type == "custom"
            winner_count: Number of winners to select
            duration_days: Duration in days until giveaway ends
            created_by: Admin ID who created the giveaway
            message_id: Telegram message ID of the announcement
            distribution_mode: "equal", "places", or "custom"
            custom_prizes: List of prizes per place (for custom mode)
            
        Returns:
            Created Giveaway object
            
        Raises:
            ValueError: If parameters are invalid
        """
        import json
        
        if prize_type not in ("nc", "custom"):
            raise ValueError("prize_type must be 'nc' or 'custom'")
        
        if prize_type == "nc" and (prize_amount is None or prize_amount <= 0):
            raise ValueError("prize_amount must be positive for NC prizes")
        
        if prize_type == "custom" and not prize_description and not custom_prizes:
            raise ValueError("prize_description or custom_prizes is required for custom prizes")
        
        if winner_count <= 0:
            raise ValueError("winner_count must be positive")
        
        if duration_days <= 0:
            raise ValueError("duration_days must be positive")
        
        ends_at = datetime.utcnow() + timedelta(days=duration_days)
        
        # Serialize custom_prizes to JSON
        custom_prizes_json = json.dumps(custom_prizes) if custom_prizes else None
        
        giveaway = Giveaway(
            prize_type=prize_type,
            prize_amount=prize_amount,
            prize_description=prize_description,
            winner_count=winner_count,
            distribution_mode=distribution_mode,
            custom_prizes=custom_prizes_json,
            message_id=message_id,
            status="active",
            ends_at=ends_at,
            created_by=created_by,
            created_at=datetime.utcnow()
        )
        
        self.session.add(giveaway)
        await self.session.commit()
        await self.session.refresh(giveaway)
        
        return giveaway

    async def add_participant(
        self,
        giveaway_id: int,
        user_id: int
    ) -> Tuple[bool, str]:
        """
        Add a participant to a giveaway.
        
        Args:
            giveaway_id: Giveaway ID
            user_id: Telegram user ID
            
        Returns:
            Tuple of (success, message):
            - (True, "success message") if participation was registered
            - (False, "error message") if participation failed
        """
        # Get giveaway
        result = await self.session.execute(
            select(Giveaway).where(Giveaway.id == giveaway_id)
        )
        giveaway = result.scalar_one_or_none()
        
        if not giveaway:
            return (False, "Розыгрыш не найден")
        
        if giveaway.status != "active":
            return (False, "Розыгрыш уже завершён или отменён")
        
        if datetime.utcnow() > giveaway.ends_at:
            return (False, "Розыгрыш уже завершён")
        
        # Check if user already participated
        if await self.is_participant(giveaway_id, user_id):
            return (False, "Вы уже участвуете в этом розыгрыше")
        
        # Add participant
        participant = GiveawayParticipant(
            giveaway_id=giveaway_id,
            user_id=user_id,
            joined_at=datetime.utcnow()
        )
        
        self.session.add(participant)
        await self.session.commit()
        
        return (True, "Вы успешно зарегистрированы в розыгрыше!")
    
    async def is_participant(self, giveaway_id: int, user_id: int) -> bool:
        """
        Check if a user is already a participant in a giveaway.
        
        Args:
            giveaway_id: Giveaway ID
            user_id: Telegram user ID
            
        Returns:
            True if user is a participant, False otherwise
        """
        result = await self.session.execute(
            select(GiveawayParticipant).where(
                and_(
                    GiveawayParticipant.giveaway_id == giveaway_id,
                    GiveawayParticipant.user_id == user_id
                )
            )
        )
        return result.scalar_one_or_none() is not None
    
    async def get_participant_count(self, giveaway_id: int) -> int:
        """
        Get the number of participants in a giveaway.
        
        Args:
            giveaway_id: Giveaway ID
            
        Returns:
            Number of participants
        """
        result = await self.session.execute(
            select(GiveawayParticipant).where(
                GiveawayParticipant.giveaway_id == giveaway_id
            )
        )
        return len(list(result.scalars().all()))
    
    async def get_participants(self, giveaway_id: int) -> List[int]:
        """
        Get all participant user IDs for a giveaway.
        
        Args:
            giveaway_id: Giveaway ID
            
        Returns:
            List of user IDs
        """
        result = await self.session.execute(
            select(GiveawayParticipant.user_id).where(
                GiveawayParticipant.giveaway_id == giveaway_id
            )
        )
        return list(result.scalars().all())

    async def get_giveaway(self, giveaway_id: int) -> Optional[Giveaway]:
        """
        Get a giveaway by ID.
        
        Args:
            giveaway_id: Giveaway ID
            
        Returns:
            Giveaway object if found, None otherwise
        """
        result = await self.session.execute(
            select(Giveaway).where(Giveaway.id == giveaway_id)
        )
        return result.scalar_one_or_none()
    
    async def draw_winners(
        self,
        giveaway_id: int,
        game_service=None,
        distribution_mode: str = None
    ) -> List[int]:
        """
        Randomly select winners from participants.
        
        Args:
            giveaway_id: Giveaway ID
            game_service: Optional GameService instance for NC distribution
            distribution_mode: Override distribution mode (uses saved mode if None)
            
        Returns:
            List of winner user IDs
            
        Raises:
            ValueError: If giveaway not found or not active
        """
        import json
        
        giveaway = await self.get_giveaway(giveaway_id)
        
        if not giveaway:
            raise ValueError("Розыгрыш не найден")
        
        if giveaway.status != "active":
            raise ValueError("Розыгрыш уже завершён или отменён")
        
        participants = await self.get_participants(giveaway_id)
        
        if not participants:
            # No participants - mark as completed with no winners
            giveaway.status = "completed"
            await self.session.commit()
            return []
        
        # Select winners (min of winner_count and participant count)
        winner_count = min(giveaway.winner_count, len(participants))
        winners = random.sample(participants, winner_count)
        
        # Use saved distribution mode if not overridden
        mode = distribution_mode or giveaway.distribution_mode or "equal"
        
        # Parse custom prizes if available
        custom_prizes = None
        if giveaway.custom_prizes:
            try:
                custom_prizes = json.loads(giveaway.custom_prizes)
            except:
                pass
        
        # Calculate prize distribution for NC prizes
        prize_amounts = []
        if giveaway.prize_type == "nc" and giveaway.prize_amount:
            if winner_count == 1:
                prize_amounts = [giveaway.prize_amount]
            elif mode == "custom" and custom_prizes:
                # Use custom prizes (ensure we have enough)
                prize_amounts = custom_prizes[:winner_count]
                # Pad with 0 if not enough custom prizes
                while len(prize_amounts) < winner_count:
                    prize_amounts.append(0)
            elif mode == "equal":
                # Split equally
                per_winner = giveaway.prize_amount // winner_count
                prize_amounts = [per_winner] * winner_count
            else:  # "places" mode - distribute by place
                total = giveaway.prize_amount
                if winner_count == 2:
                    prize_amounts = [int(total * 0.6), int(total * 0.4)]
                elif winner_count == 3:
                    prize_amounts = [int(total * 0.5), int(total * 0.3), int(total * 0.2)]
                else:
                    # For 4+ winners: 40% to 1st, rest split among others
                    first_prize = int(total * 0.4)
                    remaining = total - first_prize
                    per_other = remaining // (winner_count - 1)
                    prize_amounts = [first_prize] + [per_other] * (winner_count - 1)
        
        # Save winners
        for i, user_id in enumerate(winners):
            prize_delivered = False
            
            # Auto-distribute NC prizes
            if giveaway.prize_type == "nc" and game_service is not None and prize_amounts:
                await game_service.add_nc(user_id, prize_amounts[i])
                prize_delivered = True
            
            winner = GiveawayWinner(
                giveaway_id=giveaway_id,
                user_id=user_id,
                prize_delivered=prize_delivered
            )
            self.session.add(winner)
        
        # Mark giveaway as completed
        giveaway.status = "completed"
        await self.session.commit()
        
        return winners
    
    async def get_winner_prizes(self, giveaway_id: int, distribution_mode: str = None) -> List[Tuple[int, int]]:
        """
        Get list of (user_id, prize_amount) for winners.
        
        Args:
            giveaway_id: Giveaway ID
            distribution_mode: Override distribution mode (uses saved mode if None)
            
        Returns:
            List of tuples (user_id, prize_amount)
        """
        import json
        
        giveaway = await self.get_giveaway(giveaway_id)
        if not giveaway or giveaway.prize_type != "nc":
            return []
        
        winners = await self.get_winners(giveaway_id)
        if not winners:
            return []
        
        winner_count = len(winners)
        total = giveaway.prize_amount or 0
        mode = distribution_mode or giveaway.distribution_mode or "equal"
        
        # Parse custom prizes
        custom_prizes = None
        if giveaway.custom_prizes:
            try:
                custom_prizes = json.loads(giveaway.custom_prizes)
            except:
                pass
        
        if winner_count == 1:
            return [(winners[0].user_id, total)]
        
        if mode == "custom" and custom_prizes:
            amounts = custom_prizes[:winner_count]
            while len(amounts) < winner_count:
                amounts.append(0)
            return [(winners[i].user_id, amounts[i]) for i in range(len(winners))]
        elif mode == "equal":
            per_winner = total // winner_count
            return [(w.user_id, per_winner) for w in winners]
        else:  # places
            if winner_count == 2:
                amounts = [int(total * 0.6), int(total * 0.4)]
            elif winner_count == 3:
                amounts = [int(total * 0.5), int(total * 0.3), int(total * 0.2)]
            else:
                first_prize = int(total * 0.4)
                remaining = total - first_prize
                per_other = remaining // (winner_count - 1)
                amounts = [first_prize] + [per_other] * (winner_count - 1)
            
            return [(winners[i].user_id, amounts[i]) for i in range(len(winners))]
    
    async def cancel_giveaway(self, giveaway_id: int) -> bool:
        """
        Cancel an active giveaway.
        
        Args:
            giveaway_id: Giveaway ID
            
        Returns:
            True if cancelled successfully, False if not found or already completed
        """
        giveaway = await self.get_giveaway(giveaway_id)
        
        if not giveaway:
            return False
        
        if giveaway.status != "active":
            return False
        
        giveaway.status = "cancelled"
        await self.session.commit()
        
        return True

    async def get_active_giveaways(self) -> List[Giveaway]:
        """
        Get all active giveaways.
        
        Returns:
            List of active Giveaway objects
        """
        result = await self.session.execute(
            select(Giveaway)
            .where(Giveaway.status == "active")
            .order_by(Giveaway.ends_at.asc())
        )
        return list(result.scalars().all())
    
    async def get_past_giveaways(self, limit: int = 10) -> List[Giveaway]:
        """
        Get past (completed or cancelled) giveaways.
        
        Args:
            limit: Maximum number of giveaways to return
            
        Returns:
            List of past Giveaway objects
        """
        result = await self.session.execute(
            select(Giveaway)
            .where(Giveaway.status.in_(["completed", "cancelled"]))
            .order_by(Giveaway.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())
    
    async def check_expired_giveaways(self) -> List[Giveaway]:
        """
        Find active giveaways that have expired (ends_at < now).
        
        This is a scheduled task helper - it finds giveaways that need
        to have winners drawn.
        
        Returns:
            List of expired Giveaway objects that need processing
        """
        now = datetime.utcnow()
        result = await self.session.execute(
            select(Giveaway)
            .where(
                and_(
                    Giveaway.status == "active",
                    Giveaway.ends_at <= now
                )
            )
        )
        return list(result.scalars().all())
    
    async def get_winners(self, giveaway_id: int) -> List[GiveawayWinner]:
        """
        Get all winners for a giveaway.
        
        Args:
            giveaway_id: Giveaway ID
            
        Returns:
            List of GiveawayWinner objects
        """
        result = await self.session.execute(
            select(GiveawayWinner).where(
                GiveawayWinner.giveaway_id == giveaway_id
            )
        )
        return list(result.scalars().all())
    
    async def mark_prize_delivered(self, giveaway_id: int, user_id: int) -> bool:
        """
        Mark a custom prize as delivered to a winner.
        
        Args:
            giveaway_id: Giveaway ID
            user_id: Winner's user ID
            
        Returns:
            True if marked successfully, False if winner not found
        """
        result = await self.session.execute(
            select(GiveawayWinner).where(
                and_(
                    GiveawayWinner.giveaway_id == giveaway_id,
                    GiveawayWinner.user_id == user_id
                )
            )
        )
        winner = result.scalar_one_or_none()
        
        if not winner:
            return False
        
        winner.prize_delivered = True
        await self.session.commit()
        
        return True
    
    async def delete_giveaway(self, giveaway_id: int) -> bool:
        """
        Delete a giveaway and all related data.
        
        Args:
            giveaway_id: Giveaway ID
            
        Returns:
            True if deleted, False if not found
        """
        giveaway = await self.get_giveaway(giveaway_id)
        
        if not giveaway:
            return False
        
        # Delete winners
        await self.session.execute(
            delete(GiveawayWinner).where(GiveawayWinner.giveaway_id == giveaway_id)
        )
        
        # Delete participants
        await self.session.execute(
            delete(GiveawayParticipant).where(GiveawayParticipant.giveaway_id == giveaway_id)
        )
        
        # Delete giveaway
        await self.session.execute(
            delete(Giveaway).where(Giveaway.id == giveaway_id)
        )
        
        await self.session.commit()
        
        return True

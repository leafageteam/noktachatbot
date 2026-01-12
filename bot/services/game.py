"""Game service for managing NC balance, daily claims, promocodes, and games."""

from datetime import datetime, timedelta
from typing import List, Optional, Tuple, Dict

from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from bot.models.user import User
from bot.models.game import Promocode, PromocodeUsage, GameChallenge


# Daily claim amount
DAILY_NC_AMOUNT = 10
# Daily claim cooldown in hours
DAILY_COOLDOWN_HOURS = 24


class GameService:
    """Service for managing game-related functionality: NC balance, daily claims, promocodes."""
    
    def __init__(self, session: AsyncSession):
        self.session = session
    
    async def _get_or_create_user(self, user_id: int, first_name: str = "User", username: Optional[str] = None) -> User:
        """Get existing user or create a new one."""
        result = await self.session.execute(
            select(User).where(User.id == user_id)
        )
        user = result.scalar_one_or_none()
        
        if not user:
            user = User(
                id=user_id,
                first_name=first_name,
                username=username,
                nc_balance=0,
                created_at=datetime.utcnow()
            )
            self.session.add(user)
            await self.session.commit()
            await self.session.refresh(user)
        
        return user
    
    async def get_balance(self, user_id: int) -> int:
        """
        Get user's NC balance.
        
        Args:
            user_id: Telegram user ID
            
        Returns:
            Current NC balance (0 if user doesn't exist)
        """
        result = await self.session.execute(
            select(User.nc_balance).where(User.id == user_id)
        )
        balance = result.scalar_one_or_none()
        return balance if balance is not None else 0

    async def add_nc(self, user_id: int, amount: int, first_name: str = "User", username: Optional[str] = None) -> int:
        """
        Add NC to user's balance.
        
        Args:
            user_id: Telegram user ID
            amount: Amount of NC to add (must be positive)
            first_name: User's first name (for creating new user)
            username: User's username (for creating new user)
            
        Returns:
            New balance after addition
        """
        if amount <= 0:
            raise ValueError("Amount must be positive")
        
        user = await self._get_or_create_user(user_id, first_name, username)
        user.nc_balance += amount
        await self.session.commit()
        await self.session.refresh(user)
        
        return user.nc_balance
    
    async def deduct_nc(self, user_id: int, amount: int) -> bool:
        """
        Deduct NC from user's balance.
        
        Args:
            user_id: Telegram user ID
            amount: Amount of NC to deduct (must be positive)
            
        Returns:
            True if deduction was successful, False if insufficient balance
        """
        if amount <= 0:
            raise ValueError("Amount must be positive")
        
        result = await self.session.execute(
            select(User).where(User.id == user_id)
        )
        user = result.scalar_one_or_none()
        
        if not user or user.nc_balance < amount:
            return False
        
        user.nc_balance -= amount
        await self.session.commit()
        
        return True
    
    async def claim_daily(self, user_id: int, first_name: str = "User", username: Optional[str] = None) -> Tuple[bool, int]:
        """
        Claim daily NC bonus.
        
        Args:
            user_id: Telegram user ID
            first_name: User's first name (for creating new user)
            username: User's username (for creating new user)
            
        Returns:
            Tuple of (success, amount):
            - (True, DAILY_NC_AMOUNT) if claim was successful
            - (False, seconds_remaining) if on cooldown
        """
        user = await self._get_or_create_user(user_id, first_name, username)
        now = datetime.utcnow()
        
        # Check cooldown
        if user.last_daily_claim is not None:
            cooldown_end = user.last_daily_claim + timedelta(hours=DAILY_COOLDOWN_HOURS)
            if now < cooldown_end:
                # Still on cooldown, return remaining seconds
                remaining = (cooldown_end - now).total_seconds()
                return (False, int(remaining))
        
        # Claim successful
        user.nc_balance += DAILY_NC_AMOUNT
        user.last_daily_claim = now
        await self.session.commit()
        await self.session.refresh(user)
        
        return (True, DAILY_NC_AMOUNT)

    # ==================== Promocode Methods ====================
    
    async def create_promocode(
        self,
        code: str,
        amount: int,
        max_uses: Optional[int],
        created_by: int
    ) -> Promocode:
        """
        Create a new promocode.
        
        Args:
            code: Unique promocode string
            amount: NC amount to award
            max_uses: Maximum number of uses (None = unlimited)
            created_by: Admin ID who created the promocode
            
        Returns:
            Created Promocode object
            
        Raises:
            ValueError: If code already exists or amount is invalid
        """
        if amount <= 0:
            raise ValueError("Amount must be positive")
        
        # Check if code already exists
        result = await self.session.execute(
            select(Promocode).where(Promocode.code == code)
        )
        if result.scalar_one_or_none():
            raise ValueError(f"Promocode '{code}' already exists")
        
        promocode = Promocode(
            code=code,
            nc_amount=amount,
            max_uses=max_uses,
            current_uses=0,
            created_by=created_by,
            created_at=datetime.utcnow()
        )
        
        self.session.add(promocode)
        await self.session.commit()
        await self.session.refresh(promocode)
        
        return promocode
    
    async def use_promocode(self, user_id: int, code: str, first_name: str = "User", username: Optional[str] = None) -> Tuple[bool, str]:
        """
        Use a promocode to claim NC.
        
        Args:
            user_id: Telegram user ID
            code: Promocode string to use
            first_name: User's first name (for creating new user)
            username: User's username (for creating new user)
            
        Returns:
            Tuple of (success, message):
            - (True, "success message") if redemption was successful
            - (False, "error message") if redemption failed
        """
        # Find promocode
        result = await self.session.execute(
            select(Promocode).where(Promocode.code == code)
        )
        promocode = result.scalar_one_or_none()
        
        if not promocode:
            return (False, "Промокод не найден")
        
        # Check max uses
        if promocode.max_uses is not None and promocode.current_uses >= promocode.max_uses:
            return (False, "Промокод исчерпан")
        
        # Check if user already used this promocode
        usage_result = await self.session.execute(
            select(PromocodeUsage).where(
                (PromocodeUsage.promocode_id == promocode.id) &
                (PromocodeUsage.user_id == user_id)
            )
        )
        if usage_result.scalar_one_or_none():
            return (False, "Вы уже использовали этот промокод")
        
        # Ensure user exists
        user = await self._get_or_create_user(user_id, first_name, username)
        
        # Record usage
        usage = PromocodeUsage(
            promocode_id=promocode.id,
            user_id=user_id,
            used_at=datetime.utcnow()
        )
        self.session.add(usage)
        
        # Increment usage counter
        promocode.current_uses += 1
        
        # Add NC to user
        user.nc_balance += promocode.nc_amount
        
        await self.session.commit()
        
        return (True, f"Вы получили {promocode.nc_amount} NC!")
    
    async def delete_promocode(self, code: str) -> bool:
        """
        Delete a promocode.
        
        Args:
            code: Promocode string to delete
            
        Returns:
            True if promocode was deleted, False if not found
        """
        # Find promocode first to get its ID
        result = await self.session.execute(
            select(Promocode).where(Promocode.code == code)
        )
        promocode = result.scalar_one_or_none()
        
        if not promocode:
            return False
        
        # Delete usage records first
        await self.session.execute(
            delete(PromocodeUsage).where(PromocodeUsage.promocode_id == promocode.id)
        )
        
        # Delete promocode
        await self.session.execute(
            delete(Promocode).where(Promocode.code == code)
        )
        
        await self.session.commit()
        return True
    
    async def get_all_promocodes(self) -> List[Promocode]:
        """
        Get all promocodes.
        
        Returns:
            List of all Promocode objects
        """
        result = await self.session.execute(
            select(Promocode).order_by(Promocode.created_at.desc())
        )
        return list(result.scalars().all())
    
    async def get_promocode(self, code: str) -> Optional[Promocode]:
        """
        Get a specific promocode by code.
        
        Args:
            code: Promocode string
            
        Returns:
            Promocode object if found, None otherwise
        """
        result = await self.session.execute(
            select(Promocode).where(Promocode.code == code)
        )
        return result.scalar_one_or_none()
    
    async def get_promocode_usage_count(self, promocode_id: int) -> int:
        """
        Get the number of times a promocode has been used.
        
        Args:
            promocode_id: Promocode ID
            
        Returns:
            Number of uses
        """
        result = await self.session.execute(
            select(PromocodeUsage).where(PromocodeUsage.promocode_id == promocode_id)
        )
        return len(list(result.scalars().all()))


    # ==================== Slot Machine Methods ====================
    
    # Slot machine payout multipliers based on Telegram slot result
    # Telegram slot values: 1=bar, 2=grapes, 3=lemon, 4=seven
    # Result is encoded as: value = slot1 + slot2*4 + slot3*16 (each slot 0-3)
    SLOT_PAYOUTS: Dict[int, int] = {
        # Three of a kind (jackpots)
        64: 50,   # 777 (value 64 = 0 + 0*4 + 4*16 = 64... actually 4+4*4+4*16 = 84)
        # Let me recalculate: Telegram dice value for slots is 1-64
        # The actual mapping is complex, but we can use known values:
        # 1, 22, 43, 64 are the jackpot values (three of same symbol)
        1: 15,    # Three bars
        22: 10,   # Three grapes  
        43: 10,   # Three lemons
        64: 50,   # Three sevens (jackpot!)
    }
    
    def calculate_slot_win(self, result: int, bet: int) -> int:
        """
        Calculate slot machine winnings based on result.
        
        Telegram slot machine returns values 1-64.
        Jackpot values (three of a kind):
        - 1: Three bars (15x)
        - 22: Three grapes (10x)
        - 43: Three lemons (10x)
        - 64: Three sevens (50x - jackpot!)
        
        Args:
            result: Telegram dice value (1-64)
            bet: Bet amount
            
        Returns:
            Winnings amount (0 if no win)
        """
        multiplier = self.SLOT_PAYOUTS.get(result, 0)
        return bet * multiplier
    
    async def play_slots(
        self, 
        user_id: int, 
        bet: int,
        first_name: str = "User",
        username: Optional[str] = None
    ) -> Tuple[bool, str]:
        """
        Place a slot machine bet.
        
        Args:
            user_id: Telegram user ID
            bet: Bet amount
            first_name: User's first name
            username: User's username
            
        Returns:
            Tuple of (success, message):
            - (True, "bet placed") if bet was placed
            - (False, "error message") if bet failed
        """
        if bet <= 0:
            return (False, "Ставка должна быть положительной")
        
        # Check balance
        balance = await self.get_balance(user_id)
        if balance < bet:
            return (False, f"Недостаточно NC! У вас {balance} NC")
        
        # Deduct bet
        success = await self.deduct_nc(user_id, bet)
        if not success:
            return (False, "Не удалось списать ставку")
        
        return (True, "Ставка принята")
    
    async def process_slot_result(
        self,
        user_id: int,
        bet: int,
        result: int,
        first_name: str = "User",
        username: Optional[str] = None
    ) -> Tuple[int, int]:
        """
        Process slot machine result and update balance.
        
        Args:
            user_id: Telegram user ID
            bet: Original bet amount
            result: Telegram dice value (1-64)
            first_name: User's first name
            username: User's username
            
        Returns:
            Tuple of (winnings, new_balance)
        """
        winnings = self.calculate_slot_win(result, bet)
        
        if winnings > 0:
            new_balance = await self.add_nc(user_id, winnings, first_name, username)
        else:
            new_balance = await self.get_balance(user_id)
        
        return (winnings, new_balance)

    # ==================== Game Challenge Methods (RPS & Dice) ====================
    
    async def create_challenge(
        self,
        game_type: str,
        challenger_id: int,
        bet: int,
        first_name: str = "User",
        username: Optional[str] = None
    ) -> Tuple[bool, str, Optional[GameChallenge]]:
        """
        Create a new game challenge (RPS or Dice).
        
        Args:
            game_type: "rps" or "dice"
            challenger_id: Telegram user ID of challenger
            bet: Bet amount
            first_name: Challenger's first name
            username: Challenger's username
            
        Returns:
            Tuple of (success, message, challenge):
            - (True, "success", GameChallenge) if created
            - (False, "error", None) if failed
        """
        if game_type not in ("rps", "dice"):
            return (False, "Неверный тип игры", None)
        
        if bet <= 0:
            return (False, "Ставка должна быть положительной", None)
        
        # Check balance
        balance = await self.get_balance(challenger_id)
        if balance < bet:
            return (False, f"Недостаточно NC! У вас {balance} NC", None)
        
        # Deduct bet from challenger
        success = await self.deduct_nc(challenger_id, bet)
        if not success:
            return (False, "Не удалось списать ставку", None)
        
        # Format challenger display name
        challenger_name = f"@{username}" if username else first_name
        
        # Create challenge
        challenge = GameChallenge(
            game_type=game_type,
            challenger_id=challenger_id,
            challenger_name=challenger_name,
            bet_amount=bet,
            status="pending",
            created_at=datetime.utcnow()
        )
        
        self.session.add(challenge)
        await self.session.commit()
        await self.session.refresh(challenge)
        
        return (True, "Челлендж создан", challenge)
    
    async def accept_challenge(
        self,
        challenge_id: int,
        opponent_id: int,
        first_name: str = "User",
        username: Optional[str] = None
    ) -> Tuple[bool, str, Optional[GameChallenge]]:
        """
        Accept a game challenge.
        
        Args:
            challenge_id: Challenge ID
            opponent_id: Telegram user ID of opponent
            first_name: Opponent's first name
            username: Opponent's username
            
        Returns:
            Tuple of (success, message, challenge):
            - (True, "accepted", GameChallenge) if accepted
            - (False, "error", None) if failed
        """
        # Get challenge
        result = await self.session.execute(
            select(GameChallenge).where(GameChallenge.id == challenge_id)
        )
        challenge = result.scalar_one_or_none()
        
        if not challenge:
            return (False, "Челлендж не найден", None)
        
        if challenge.status != "pending":
            return (False, "Челлендж уже принят или завершён", None)
        
        if challenge.challenger_id == opponent_id:
            return (False, "Нельзя принять свой челлендж", None)
        
        # Check opponent's balance
        balance = await self.get_balance(opponent_id)
        if balance < challenge.bet_amount:
            return (False, f"Недостаточно NC! У вас {balance} NC, нужно {challenge.bet_amount} NC", None)
        
        # Deduct bet from opponent
        success = await self.deduct_nc(opponent_id, challenge.bet_amount)
        if not success:
            return (False, "Не удалось списать ставку", None)
        
        # Format opponent display name
        opponent_name = f"@{username}" if username else first_name
        
        # Update challenge
        challenge.opponent_id = opponent_id
        challenge.opponent_name = opponent_name
        challenge.status = "accepted"
        await self.session.commit()
        await self.session.refresh(challenge)
        
        return (True, "Челлендж принят", challenge)
    
    async def get_challenge(self, challenge_id: int) -> Optional[GameChallenge]:
        """Get a challenge by ID."""
        result = await self.session.execute(
            select(GameChallenge).where(GameChallenge.id == challenge_id)
        )
        return result.scalar_one_or_none()
    
    async def resolve_challenge(
        self,
        challenge_id: int,
        winner_id: Optional[int]  # None = draw
    ) -> Tuple[bool, str, int, int]:
        """
        Resolve a game challenge and distribute winnings.
        
        Args:
            challenge_id: Challenge ID
            winner_id: Winner's user ID (None for draw)
            
        Returns:
            Tuple of (success, message, winner_balance, loser_balance):
            For draw: (success, message, challenger_balance, opponent_balance)
        """
        # Get challenge
        result = await self.session.execute(
            select(GameChallenge).where(GameChallenge.id == challenge_id)
        )
        challenge = result.scalar_one_or_none()
        
        if not challenge:
            return (False, "Челлендж не найден", 0, 0)
        
        if challenge.status != "accepted":
            return (False, "Челлендж не в статусе 'accepted'", 0, 0)
        
        total_pot = challenge.bet_amount * 2
        
        if winner_id is None:
            # Draw - return bets to both players
            challenger_balance = await self.add_nc(
                challenge.challenger_id, 
                challenge.bet_amount
            )
            opponent_balance = await self.add_nc(
                challenge.opponent_id, 
                challenge.bet_amount
            )
            
            challenge.status = "completed"
            challenge.winner_id = None
            await self.session.commit()
            
            return (True, "Ничья! Ставки возвращены", challenger_balance, opponent_balance)
        
        # Winner takes all
        winner_balance = await self.add_nc(winner_id, total_pot)
        
        # Get loser balance
        loser_id = challenge.opponent_id if winner_id == challenge.challenger_id else challenge.challenger_id
        loser_balance = await self.get_balance(loser_id)
        
        challenge.status = "completed"
        challenge.winner_id = winner_id
        await self.session.commit()
        
        return (True, "Игра завершена", winner_balance, loser_balance)
    
    async def cancel_challenge(self, challenge_id: int) -> Tuple[bool, str]:
        """
        Cancel a pending challenge and return bet to challenger.
        
        Args:
            challenge_id: Challenge ID
            
        Returns:
            Tuple of (success, message)
        """
        result = await self.session.execute(
            select(GameChallenge).where(GameChallenge.id == challenge_id)
        )
        challenge = result.scalar_one_or_none()
        
        if not challenge:
            return (False, "Челлендж не найден")
        
        if challenge.status != "pending":
            return (False, "Можно отменить только ожидающий челлендж")
        
        # Return bet to challenger
        await self.add_nc(challenge.challenger_id, challenge.bet_amount)
        
        # Delete challenge
        await self.session.execute(
            delete(GameChallenge).where(GameChallenge.id == challenge_id)
        )
        await self.session.commit()
        
        return (True, "Челлендж отменён, ставка возвращена")

    # ==================== RPS Game Logic ====================
    
    RPS_CHOICES = {"rock": "🪨", "paper": "📄", "scissors": "✂️"}
    
    def resolve_rps(self, choice1: str, choice2: str) -> Optional[int]:
        """
        Determine RPS winner.
        
        Args:
            choice1: First player's choice (rock/paper/scissors)
            choice2: Second player's choice (rock/paper/scissors)
            
        Returns:
            1 if player 1 wins, 2 if player 2 wins, None if draw
        """
        if choice1 == choice2:
            return None  # Draw
        
        wins = {
            ("rock", "scissors"): 1,
            ("scissors", "paper"): 1,
            ("paper", "rock"): 1,
            ("scissors", "rock"): 2,
            ("paper", "scissors"): 2,
            ("rock", "paper"): 2,
        }
        
        return wins.get((choice1, choice2))

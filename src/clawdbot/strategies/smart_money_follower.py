"""
Smart Money Follower Strategy

Follows top-performing Polymarket traders.
"""
import logging
from typing import List
from datetime import datetime

from src.clawdbot.core import (
    Strategy, SignalDetector, Signal, SignalType,
    SignalStrength, ClawdbotConfig
)

logger = logging.getLogger(__name__)


class WhaleMoveDetector(SignalDetector):
    """Detects large moves by top traders."""
    
    def __init__(self, min_position_size: float = 1000.0):
        super().__init__("WhaleMoveDetector")
        self.min_position_size = min_position_size
        self.tracked_wallets = set()
    
    def add_tracked_wallet(self, wallet: str):
        """Add a wallet to track."""
        self.tracked_wallets.add(wallet.lower())
    
    async def detect(self) -> List[Signal]:
        """Detect whale moves."""
        signals = []
        
        # In real implementation:
        # - Query recent trades from DB
        # - Check if any are from tracked wallets
        # - Check position size
        # - Generate signal
        
        # Placeholder for now
        return signals


class SmartMoneyFollowerStrategy(Strategy):
    """
    Strategy: Follow top Polymarket traders.
    
    Tracks high-alpha traders and copies their moves
    with configurable delay and position sizing.
    """
    
    def __init__(self, config: ClawdbotConfig):
        super().__init__("SmartMoneyFollower", config)
        
        self.detector = WhaleMoveDetector()
        self.add_detector(self.detector)
    
    def load_top_traders(self, db_session, limit: int = 20):
        """Load top traders by alpha score."""
        from src.models import Trader
        
        traders = db_session.query(Trader).filter(
            Trader.is_tracked == True,
            Trader.alpha_score.isnot(None)
        ).order_by(Trader.alpha_score.desc()).limit(limit).all()
        
        for trader in traders:
            self.detector.add_tracked_wallet(trader.wallet_address)
        
        logger.info(f"Loaded {len(traders)} top traders to follow")

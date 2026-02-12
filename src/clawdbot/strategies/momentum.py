"""
Momentum Surfing Strategy

Detects rapid price movements (>10% in 5 minutes) and rides the momentum.
"""
import logging
from typing import List, Optional, Dict
from datetime import datetime, timedelta
from dataclasses import dataclass, field
from collections import deque

from src.clawdbot.core import (
    Strategy, SignalDetector, Signal, SignalType,
    SignalStrength, ClawdbotConfig
)
from src.clawdbot.connectors.polymarket import PolymarketConnector

logger = logging.getLogger(__name__)


@dataclass
class PricePoint:
    """Single price observation."""
    timestamp: datetime
    price: float
    volume: float = 0


@dataclass
class MomentumWindow:
    """Track price momentum over time window."""
    condition_id: str
    ticker: str
    prices: deque = field(default_factory=lambda: deque(maxlen=100))
    
    def add_price(self, price: float, volume: float = 0):
        """Add new price point."""
        self.prices.append(PricePoint(
            timestamp=datetime.utcnow(),
            price=price,
            volume=volume
        ))
    
    def get_price_change(self, minutes: int = 5) -> Optional[float]:
        """Calculate price change over last N minutes."""
        cutoff = datetime.utcnow() - timedelta(minutes=minutes)
        
        recent = [p for p in self.prices if p.timestamp >= cutoff]
        if len(recent) < 2:
            return None
        
        old_price = recent[0].price
        new_price = recent[-1].price
        
        return (new_price - old_price) / old_price if old_price > 0 else 0
    
    def get_trend(self, minutes: int = 5) -> str:
        """Determine trend direction."""
        change = self.get_price_change(minutes)
        if change is None:
            return "UNKNOWN"
        if change > 0.05:
            return "STRONG_UP"
        if change > 0.02:
            return "UP"
        if change < -0.05:
            return "STRONG_DOWN"
        if change < -0.02:
            return "DOWN"
        return "FLAT"
    
    def get_volume(self, minutes: int = 5) -> float:
        """Get total volume in window."""
        cutoff = datetime.utcnow() - timedelta(minutes=minutes)
        return sum(p.volume for p in self.prices if p.timestamp >= cutoff)
    
    @property
    def current_price(self) -> Optional[float]:
        """Get most recent price."""
        return self.prices[-1].price if self.prices else None


class MomentumDetector(SignalDetector):
    """
    Detects momentum moves and generates signals to ride them.
    
    Strategy:
    - Monitor price every 30 seconds
    - Calculate % change over 5-minute window
    - If change > threshold, generate momentum signal
    - Hold for momentum continuation or reversal
    """
    
    def __init__(self,
                 connector: PolymarketConnector,
                 lookback_minutes: int = 5,
                 move_threshold: float = 0.10,  # 10% move
                 strong_move_threshold: float = 0.15,  # 15% = strong
                 min_volume: float = 5000,
                 momentum_confirmation: bool = True,
                 max_hold_minutes: int = 30):
        super().__init__("MomentumSurfing")
        self.connector = connector
        self.lookback = lookback_minutes
        self.threshold = move_threshold
        self.strong_threshold = strong_move_threshold
        self.min_volume = min_volume
        self.confirmation = momentum_confirmation
        self.max_hold = max_hold_minutes
        
        self.windows: Dict[str, MomentumWindow] = {}
        self.signaled_markets: Dict[str, datetime] = {}  # Cooldown tracker
    
    def add_market(self, condition_id: str, ticker: str = ""):
        """Add a market to monitor."""
        self.windows[condition_id] = MomentumWindow(
            condition_id=condition_id,
            ticker=ticker or condition_id[:12]
        )
    
    async def detect(self) -> List[Signal]:
        """Scan for momentum moves."""
        signals = []
        
        for condition_id, window in self.windows.items():
            try:
                # Check cooldown (don't signal same market twice in 10 min)
                last_signal = self.signaled_markets.get(condition_id)
                if last_signal and datetime.utcnow() - last_signal < timedelta(minutes=10):
                    continue
                
                # Fetch current price
                price = await self.connector.get_price(condition_id)
                if price is None:
                    continue
                
                # Add to window
                window.add_price(price)
                
                # Need enough data
                if len(window.prices) < 3:
                    continue
                
                # Calculate momentum
                change_pct = window.get_price_change(self.lookback)
                if change_pct is None:
                    continue
                
                # Check for significant move
                if abs(change_pct) >= self.threshold:
                    signal = self._create_momentum_signal(
                        window, change_pct
                    )
                    if signal:
                        signals.append(signal)
                        self.signaled_markets[condition_id] = datetime.utcnow()
                        
            except Exception as e:
                logger.error(f"Error analyzing momentum for {condition_id}: {e}")
        
        return signals
    
    def _create_momentum_signal(self,
                                 window: MomentumWindow,
                                 change_pct: float) -> Optional[Signal]:
        """Create momentum signal if conditions met."""
        current_price = window.current_price
        if current_price is None:
            return None
        
        # Determine direction
        is_up = change_pct > 0
        
        # Confirmation check: Is momentum accelerating?
        if self.confirmation:
            trend_1min = window.get_trend(1)
            trend_5min = window.get_trend(5)
            
            # Want both short and medium term aligned
            if is_up and not (trend_1min in ["UP", "STRONG_UP"] and trend_5min in ["UP", "STRONG_UP"]):
                return None
            if not is_up and not (trend_1min in ["DOWN", "STRONG_DOWN"] and trend_5min in ["DOWN", "STRONG_DOWN"]):
                return None
        
        # Determine strength
        if abs(change_pct) >= self.strong_threshold:
            strength = SignalStrength.STRONG
        else:
            strength = SignalStrength.MEDIUM
        
        # Calculate targets
        if is_up:
            side = "BUY_YES"
            outcome = "YES"
            # Ride momentum up, target 1.5x the move
            target_price = min(0.95, current_price + (change_pct * 0.5))
            stop_loss = current_price - (change_pct * 0.3)
            reasoning = f"STRONG UP MOMENTUM: +{change_pct:.1%} in {self.lookback}min"
        else:
            side = "BUY_NO"
            outcome = "NO"
            # Price going down, buy NO
            no_price = 1 - current_price
            target_price = min(0.95, no_price + (abs(change_pct) * 0.5))
            stop_loss = no_price - (abs(change_pct) * 0.3)
            reasoning = f"STRONG DOWN MOMENTUM: {change_pct:.1%} in {self.lookback}min"
        
        # Confidence based on move size
        confidence = min(0.9, 0.5 + abs(change_pct))
        
        return Signal(
            id=f"mom_{window.condition_id[:8]}_{int(datetime.utcnow().timestamp())}",
            timestamp=datetime.utcnow(),
            signal_type=SignalType.MOMENTUM,
            market_id=window.condition_id,
            market_name=window.ticker,
            outcome=outcome,
            strength=strength,
            confidence_score=confidence,
            source=self.name,
            current_price=current_price if is_up else 1 - current_price,
            target_price=target_price,
            entry_threshold=current_price if is_up else 1 - current_price,
            exit_threshold=target_price,
            metadata={
                "strategy": "momentum",
                "side": side,
                "move_pct": change_pct,
                "lookback_minutes": self.lookback,
                "stop_loss": stop_loss,
                "max_hold_minutes": self.max_hold,
                "trend_1min": window.get_trend(1),
                "trend_5min": window.get_trend(5)
            },
            reasoning=reasoning,
            supporting_data={
                "price_history": [
                    {"time": p.timestamp.isoformat(), "price": p.price}
                    for p in list(window.prices)[-20:]
                ]
            }
        )


class MomentumStrategy(Strategy):
    """Momentum Surfing Strategy."""
    
    def __init__(self, config: ClawdbotConfig, **kwargs):
        super().__init__("Momentum", config)
        
        self.connector = PolymarketConnector()
        
        self.detector = MomentumDetector(
            connector=self.connector,
            lookback_minutes=kwargs.get("lookback", 5),
            move_threshold=kwargs.get("threshold", 0.10),
            strong_move_threshold=kwargs.get("strong_threshold", 0.15),
            min_volume=kwargs.get("min_volume", 5000),
            max_hold_minutes=kwargs.get("max_hold", 30)
        )
        
        self.add_detector(self.detector)
    
    def add_market(self, condition_id: str, ticker: str = ""):
        self.detector.add_market(condition_id, ticker)
    
    async def run_cycle(self) -> List[Signal]:
        return await self.detector.detect()

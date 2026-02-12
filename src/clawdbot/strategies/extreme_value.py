"""
Extreme Value Harvesting Strategy

Buy when price is extremely low (< 0.10) or extremely high (> 0.90),
sell when it normalizes to fair value.

Inspired by Clawdbot weather trading pattern.
"""
import logging
from typing import List, Optional, Dict
from datetime import datetime, timedelta
from dataclasses import dataclass

from src.clawdbot.core import (
    Strategy, SignalDetector, Signal, SignalType, 
    SignalStrength, ClawdbotConfig
)
from src.clawdbot.connectors.polymarket import PolymarketConnector

logger = logging.getLogger(__name__)


@dataclass
class MarketState:
    """Track market state for value analysis."""
    ticker: str
    condition_id: str
    current_price: float
    bid: float
    ask: float
    volume_24h: float
    last_updated: datetime
    
    @property
    def spread(self) -> float:
        return self.ask - self.bid
    
    @property
    def is_extreme_low(self) -> bool:
        """Price below 10¢ indicates extreme pessimism."""
        return self.current_price < 0.10
    
    @property
    def is_extreme_high(self) -> bool:
        """Price above 90¢ indicates extreme optimism."""
        return self.current_price > 0.90
    
    @property
    def is_liquid(self, min_volume: float = 10000) -> bool:
        """Minimum $10k volume for tradeable market."""
        return self.volume_24h >= min_volume


class ExtremeValueDetector(SignalDetector):
    """
    Detects extreme price values for mean reversion trading.
    
    Strategy:
    - Buy YES when price < 0.10 (oversold)
    - Buy NO when price > 0.90 (overbought)  
    - Target exit at 0.35-0.45 (fair value range)
    - Stop loss at 0.05 or 0.95 (extreme gets more extreme)
    """
    
    def __init__(self,
                 connector: PolymarketConnector,
                 entry_threshold_low: float = 0.10,
                 entry_threshold_high: float = 0.90,
                 exit_target_low: float = 0.35,
                 exit_target_high: float = 0.65,
                 stop_loss_low: float = 0.05,
                 stop_loss_high: float = 0.95,
                 min_volume: float = 10000,
                 max_hold_hours: int = 72):
        super().__init__("ExtremeValue")
        self.connector = connector
        self.entry_low = entry_threshold_low
        self.entry_high = entry_threshold_high
        self.exit_low = exit_target_low
        self.exit_high = exit_target_high
        self.stop_low = stop_loss_low
        self.stop_high = stop_loss_high
        self.min_volume = min_volume
        self.max_hold_hours = max_hold_hours
        
        # Track markets we're monitoring
        self.markets: Dict[str, MarketState] = {}
        self.price_history: Dict[str, List[Dict]] = {}
    
    def add_market(self, condition_id: str, ticker: str = ""):
        """Add a market to monitor."""
        self.markets[condition_id] = MarketState(
            ticker=ticker or condition_id[:12],
            condition_id=condition_id,
            current_price=0.5,
            bid=0.49,
            ask=0.51,
            volume_24h=0,
            last_updated=datetime.utcnow()
        )
    
    def load_markets_from_db(self, db_session, min_volume: float = 10000):
        """Load active markets from database."""
        # Would query active markets with sufficient volume
        # For now, placeholder
        pass
    
    async def detect(self) -> List[Signal]:
        """Scan for extreme value opportunities."""
        signals = []
        
        for condition_id, market in self.markets.items():
            try:
                # Fetch current price
                price = await self.connector.get_price(condition_id)
                
                if price is None:
                    continue
                
                # Update market state
                market.current_price = price
                market.last_updated = datetime.utcnow()
                
                # Store in history
                if condition_id not in self.price_history:
                    self.price_history[condition_id] = []
                
                self.price_history[condition_id].append({
                    "timestamp": datetime.utcnow(),
                    "price": price
                })
                
                # Keep only last 100 data points
                self.price_history[condition_id] = self.price_history[condition_id][-100:]
                
                # Check for extreme values
                signal = self._analyze_extreme_value(market)
                if signal:
                    signals.append(signal)
                    
            except Exception as e:
                logger.error(f"Error analyzing {condition_id}: {e}")
        
        return signals
    
    def _analyze_extreme_value(self, market: MarketState) -> Optional[Signal]:
        """Analyze if current price represents extreme value."""
        price = market.current_price
        
        # EXTREME LOW: Price < 10¢
        if price < self.entry_low:
            # Check if it's not continuing to fall
            history = self.price_history.get(market.condition_id, [])
            if len(history) >= 3:
                recent_prices = [h["price"] for h in history[-3:]]
                # Only signal if price stabilized or bouncing
                if recent_prices[-1] >= recent_prices[-2]:  # Not falling
                    return self._create_signal(
                        market=market,
                        signal_type="EXTREME_LOW",
                        side="BUY_YES",
                        current_price=price,
                        target_price=self.exit_low,
                        stop_loss=self.stop_low,
                        confidence=self._calculate_confidence(price, "low")
                    )
        
        # EXTREME HIGH: Price > 90¢
        elif price > self.entry_high:
            # Check if it's not continuing to rise
            history = self.price_history.get(market.condition_id, [])
            if len(history) >= 3:
                recent_prices = [h["price"] for h in history[-3:]]
                # Only signal if price stabilized or pulling back
                if recent_prices[-1] <= recent_prices[-2]:  # Not rising
                    return self._create_signal(
                        market=market,
                        signal_type="EXTREME_HIGH",
                        side="BUY_NO",
                        current_price=1 - price,  # Price from NO perspective
                        target_price=1 - self.exit_high,
                        stop_loss=1 - self.stop_high,
                        confidence=self._calculate_confidence(price, "high")
                    )
        
        return None
    
    def _create_signal(self,
                       market: MarketState,
                       signal_type: str,
                       side: str,
                       current_price: float,
                       target_price: float,
                       stop_loss: float,
                       confidence: float) -> Signal:
        """Create a trading signal."""
        
        # Determine strength based on how extreme
        if signal_type == "EXTREME_LOW":
            if market.current_price < 0.05:
                strength = SignalStrength.CONVICTION
                reasoning = f"EXTREME OVERSOLD: Price at {market.current_price:.1%} is severely undervalued"
            else:
                strength = SignalStrength.STRONG
                reasoning = f"OVERSOLD: Price at {market.current_price:.1%} below {self.entry_low:.0%} threshold"
        else:
            if market.current_price > 0.95:
                strength = SignalStrength.CONVICTION
                reasoning = f"EXTREME OVERBOUGHT: Price at {market.current_price:.1%} is severely overvalued"
            else:
                strength = SignalStrength.STRONG
                reasoning = f"OVERBOUGHT: Price at {market.current_price:.1%} above {self.entry_high:.0%} threshold"
        
        return Signal(
            id=f"ev_{market.condition_id[:8]}_{int(datetime.utcnow().timestamp())}",
            timestamp=datetime.utcnow(),
            signal_type=SignalType.CUSTOM,
            market_id=market.condition_id,
            market_name=market.ticker,
            outcome="YES" if side == "BUY_YES" else "NO",
            strength=strength,
            confidence_score=confidence,
            source=self.name,
            current_price=current_price,
            target_price=target_price,
            entry_threshold=current_price,
            exit_threshold=target_price,
            metadata={
                "strategy": "extreme_value",
                "signal_subtype": signal_type,
                "side": side,
                "stop_loss": stop_loss,
                "max_hold_hours": self.max_hold_hours,
                "volume_24h": market.volume_24h
            },
            reasoning=reasoning,
            supporting_data={
                "price_history": self.price_history.get(market.condition_id, [])[-10:],
                "market_state": {
                    "bid": market.bid,
                    "ask": market.ask,
                    "spread": market.spread
                }
            }
        )
    
    def _calculate_confidence(self, price: float, extreme: str) -> float:
        """
        Calculate confidence score based on how extreme the price is.
        
        More extreme = higher confidence (but also higher risk).
        """
        if extreme == "low":
            # Price 0.10 -> 0.65 confidence
            # Price 0.05 -> 0.85 confidence
            # Price 0.01 -> 0.95 confidence
            confidence = 0.95 - (price * 3)
        else:
            # Price 0.90 -> 0.65 confidence
            # Price 0.95 -> 0.85 confidence
            # Price 0.99 -> 0.95 confidence
            confidence = 0.95 - ((1 - price) * 3)
        
        return max(0.5, min(0.95, confidence))


class ExtremeValueStrategy(Strategy):
    """
    Extreme Value Harvesting Strategy.
    
    Configurable parameters:
    - entry_threshold_low: Buy YES below this (default 0.10)
    - entry_threshold_high: Buy NO above this (default 0.90)
    - exit_target: Target price for mean reversion
    - stop_loss: Hard stop if extreme gets more extreme
    """
    
    def __init__(self, config: ClawdbotConfig, **kwargs):
        super().__init__("ExtremeValue", config)
        
        self.connector = PolymarketConnector()
        
        # Create detector with config or defaults
        self.detector = ExtremeValueDetector(
            connector=self.connector,
            entry_threshold_low=kwargs.get("entry_low", 0.10),
            entry_threshold_high=kwargs.get("entry_high", 0.90),
            exit_target_low=kwargs.get("exit_low", 0.35),
            exit_target_high=kwargs.get("exit_high", 0.65),
            stop_loss_low=kwargs.get("stop_low", 0.05),
            stop_loss_high=kwargs.get("stop_high", 0.95),
            min_volume=kwargs.get("min_volume", 10000),
            max_hold_hours=kwargs.get("max_hold_hours", 72)
        )
        
        self.add_detector(self.detector)
    
    def add_market(self, condition_id: str, ticker: str = ""):
        """Add a market to monitor."""
        self.detector.add_market(condition_id, ticker)
    
    async def run_cycle(self) -> List[Signal]:
        """Run one detection cycle."""
        return await self.detector.detect()

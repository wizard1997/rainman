"""
Cross-Correlation Arbitrage Strategy

Trade when related markets diverge in price.
"""
import logging
from typing import List, Dict, Tuple, Optional
from datetime import datetime
from dataclasses import dataclass

import numpy as np

from src.clawdbot.core import (
    Strategy, SignalDetector, Signal, SignalType,
    SignalStrength, ClawdbotConfig
)
from src.clawdbot.connectors.polymarket import PolymarketConnector
from src.clawdbot.connectors.kalshi import KalshiConnector

logger = logging.getLogger(__name__)


@dataclass
class CorrelatedPair:
    """Two markets that should move together."""
    name: str
    market_a_id: str
    market_a_platform: str  # "polymarket" or "kalshi"
    market_b_id: str
    market_b_platform: str
    historical_correlation: float = 0.85
    divergence_threshold: float = 0.08
    
    def __hash__(self):
        return hash((self.market_a_id, self.market_b_id))


class CorrelationDetector(SignalDetector):
    """
    Detects when correlated markets diverge in price.
    
    Examples:
    - "Trump wins" vs "Republican wins White House"
    - "BTC > $100k" vs "ETH > $5k"
    - "Fed hikes" vs "10Y Treasury yield > X%"
    """
    
    def __init__(self,
                 pm_connector: PolymarketConnector,
                 kalshi_connector: KalshiConnector,
                 divergence_threshold: float = 0.08,
                 min_correlation: float = 0.75):
        super().__init__("CorrelationArb")
        self.pm = pm_connector
        self.kalshi = kalshi_connector
        self.threshold = divergence_threshold
        self.min_correlation = min_correlation
        
        self.pairs: List[CorrelatedPair] = []
        self.price_history: Dict[str, List] = {}
    
    def add_pair(self, pair: CorrelatedPair):
        """Add a correlated pair to monitor."""
        self.pairs.append(pair)
        logger.info(f"Added pair: {pair.name}")
    
    def add_pairs_from_db(self, db_session):
        """Load pairs from database."""
        # Would load from MarketPair table
        pass
    
    async def detect(self) -> List[Signal]:
        """Scan for divergences between correlated pairs."""
        signals = []
        
        for pair in self.pairs:
            try:
                # Fetch prices from both markets
                price_a = await self._get_price(pair.market_a_id, pair.market_a_platform)
                price_b = await self._get_price(pair.market_b_id, pair.market_b_platform)
                
                if price_a is None or price_b is None:
                    continue
                
                # Store in history
                self._store_price(pair.market_a_id, price_a)
                self._store_price(pair.market_b_id, price_b)
                
                # Calculate divergence
                # If correlation is positive, prices should move together
                divergence = abs(price_a - price_b)
                
                if divergence >= self.threshold:
                    signal = self._create_signal(pair, price_a, price_b, divergence)
                    if signal:
                        signals.append(signal)
                        
            except Exception as e:
                logger.error(f"Error analyzing pair {pair.name}: {e}")
        
        return signals
    
    async def _get_price(self, market_id: str, platform: str) -> Optional[float]:
        """Get price from appropriate connector."""
        if platform == "polymarket":
            return await self.pm.get_price(market_id)
        elif platform == "kalshi":
            return await self.kalshi.get_price(market_id)
        return None
    
    def _store_price(self, market_id: str, price: float):
        """Store price in history."""
        if market_id not in self.price_history:
            self.price_history[market_id] = []
        
        self.price_history[market_id].append({
            "timestamp": datetime.utcnow(),
            "price": price
        })
        
        # Keep last 50 prices
        self.price_history[market_id] = self.price_history[market_id][-50:]
    
    def _create_signal(self,
                       pair: CorrelatedPair,
                       price_a: float,
                       price_b: float,
                       divergence: float) -> Optional[Signal]:
        """Create arbitrage signal."""
        
        # Determine which is cheaper
        if price_a < price_b:
            cheap_platform = pair.market_a_platform
            cheap_id = pair.market_a_id
            cheap_price = price_a
            expensive_price = price_b
        else:
            cheap_platform = pair.market_b_platform
            cheap_id = pair.market_b_id
            cheap_price = price_b
            expensive_price = price_a
        
        # Calculate expected profit
        expected_profit = divergence * 0.7  # Assume 70% convergence
        
        # Confidence based on historical correlation
        confidence = pair.historical_correlation
        
        # Only trade if correlation is high enough
        if confidence < self.min_correlation:
            return None
        
        return Signal(
            id=f"corr_{pair.name.replace(' ', '_')[:15]}_{int(datetime.utcnow().timestamp())}",
            timestamp=datetime.utcnow(),
            signal_type=SignalType.ARBITRAGE,
            market_id=cheap_id,
            market_name=pair.name,
            outcome="YES",
            strength=SignalStrength.STRONG if divergence > 0.15 else SignalStrength.MEDIUM,
            confidence_score=confidence,
            source=self.name,
            current_price=cheap_price,
            target_price=expensive_price * 0.95,  # Target 95% convergence
            entry_threshold=cheap_price,
            exit_threshold=expensive_price * 0.95,
            metadata={
                "strategy": "correlation_arb",
                "pair_name": pair.name,
                "cheap_platform": cheap_platform,
                "cheap_price": cheap_price,
                "expensive_price": expensive_price,
                "divergence": divergence,
                "expected_profit": expected_profit
            },
            reasoning=f"CORRELATION DIVERGENCE: {pair.name} shows {divergence:.1%} spread. "
                     f"Buy on {cheap_platform} at {cheap_price:.2f}, "
                     f"expect convergence to {expensive_price * 0.95:.2f}",
            supporting_data={
                "historical_correlation": pair.historical_correlation,
                "price_a_history": self.price_history.get(pair.market_a_id, [])[-10:],
                "price_b_history": self.price_history.get(pair.market_b_id, [])[-10:]
            }
        )


class CorrelationStrategy(Strategy):
    """Cross-Correlation Arbitrage Strategy."""
    
    def __init__(self, config: ClawdbotConfig, **kwargs):
        super().__init__("CorrelationArb", config)
        
        self.pm = PolymarketConnector()
        self.kalshi = KalshiConnector()
        
        self.detector = CorrelationDetector(
            pm_connector=self.pm,
            kalshi_connector=self.kalshi,
            divergence_threshold=kwargs.get("threshold", 0.08),
            min_correlation=kwargs.get("min_correlation", 0.75)
        )
        
        self.add_detector(self.detector)
        
        # Add some default pairs
        self._add_default_pairs()
    
    def _add_default_pairs(self):
        """Add default correlated pairs."""
        # These would be loaded from config or DB in production
        example_pairs = [
            # Trump/Russia politics
            CorrelatedPair(
                name="Trump vs GOP President",
                market_a_id="0x...",  # Trump wins
                market_a_platform="polymarket",
                market_b_id="KX...",  # Republican wins
                market_b_platform="kalshi",
                historical_correlation=0.92
            ),
            # Crypto correlation
            CorrelatedPair(
                name="BTC vs ETH High Prices",
                market_a_id="0x...",  # BTC > $100k
                market_a_platform="polymarket",
                market_b_id="0x...",  # ETH > $5k
                market_b_platform="polymarket",
                historical_correlation=0.85
            ),
        ]
        
        for pair in example_pairs:
            self.detector.add_pair(pair)
    
    def add_pair(self, pair: CorrelatedPair):
        """Add a custom pair."""
        self.detector.add_pair(pair)
    
    async def run_cycle(self) -> List[Signal]:
        return await self.detector.detect()

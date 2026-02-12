"""
Divergence Arbitrage Strategy - Polymarket → Kalshi

Detects price divergences between Polymarket and Kalshi
for the same (or highly correlated) markets.
"""
import logging
from typing import List, Dict, Optional
from datetime import datetime
import asyncio

from src.clawdbot.core import (
    Strategy, SignalDetector, Signal, SignalType, 
    SignalStrength, Position, ClawdbotConfig
)
from src.clawdbot.connectors.polymarket import PolymarketConnector
from src.clawdbot.connectors.kalshi import KalshiConnector

logger = logging.getLogger(__name__)


class PriceDivergenceDetector(SignalDetector):
    """
    Detects price divergences between Polymarket and Kalshi.
    """
    
    def __init__(self, 
                 polymarket: PolymarketConnector,
                 kalshi: KalshiConnector,
                 min_divergence_pct: float = 5.0,
                 min_correlation: float = 0.8):
        super().__init__("PriceDivergenceDetector")
        self.pm = polymarket
        self.kalshi = kalshi
        self.min_divergence_pct = min_divergence_pct
        self.min_correlation = min_correlation
        
        # Market pairs: {polymarket_condition_id: kalshi_ticker}
        self.market_pairs: Dict[str, str] = {}
        self.price_history: Dict[str, List[Dict]] = {}
        
    def add_market_pair(self, pm_condition_id: str, kalshi_ticker: str):
        """Add a pair of markets to monitor."""
        self.market_pairs[pm_condition_id] = kalshi_ticker
        logger.info(f"Added market pair: {pm_condition_id} <-> {kalshi_ticker}")
    
    def load_market_pairs_from_db(self, db_session):
        """Load mapped markets from database."""
        from src.models import MarketPair
        
        pairs = db_session.query(MarketPair).all()
        for pair in pairs:
            self.add_market_pair(pair.pm_condition_id, pair.kalshi_ticker)
        
        logger.info(f"Loaded {len(pairs)} market pairs from DB")
    
    async def detect(self) -> List[Signal]:
        """Detect price divergences."""
        signals = []
        
        for pm_condition_id, kalshi_ticker in self.market_pairs.items():
            try:
                # Get current prices
                pm_price = await self.pm.get_price(pm_condition_id)
                kalshi_price = await self.kalshi.get_price(kalshi_ticker)
                
                if pm_price is None or kalshi_price is None:
                    continue
                
                # Calculate divergence
                # Positive = Polymarket higher (buy on Kalshi)
                # Negative = Kalshi higher (buy on Polymarket)
                divergence_pct = ((pm_price - kalshi_price) / kalshi_price) * 100
                
                # Store in history
                pair_key = f"{pm_condition_id}:{kalshi_ticker}"
                if pair_key not in self.price_history:
                    self.price_history[pair_key] = []
                
                self.price_history[pair_key].append({
                    "timestamp": datetime.utcnow(),
                    "pm_price": pm_price,
                    "kalshi_price": kalshi_price,
                    "divergence": divergence_pct
                })
                
                # Keep only last 100 data points
                self.price_history[pair_key] = self.price_history[pair_key][-100:]
                
                # Check for significant divergence
                if abs(divergence_pct) >= self.min_divergence_pct:
                    signal = self._create_signal(
                        pm_condition_id, kalshi_ticker,
                        pm_price, kalshi_price, divergence_pct
                    )
                    signals.append(signal)
                    
            except Exception as e:
                logger.error(f"Error checking {pm_condition_id}: {e}")
        
        return signals
    
    def _create_signal(self, pm_condition_id: str, kalshi_ticker: str,
                       pm_price: float, kalshi_price: float, 
                       divergence_pct: float) -> Signal:
        """Create a signal from divergence data."""
        
        # Determine direction
        if divergence_pct > 0:
            # Polymarket higher → Buy on Kalshi
            direction = "BUY_KALSHI"
            target_platform = "kalshi"
            entry_price = kalshi_price
            target_price = pm_price * 0.95  # Expect 95% convergence
        else:
            # Kalshi higher → Buy on Polymarket  
            direction = "BUY_POLYMARKET"
            target_platform = "polymarket"
            entry_price = pm_price
            target_price = kalshi_price * 0.95
        
        # Calculate confidence based on divergence size
        confidence = min(abs(divergence_pct) / 20.0, 1.0)  # Max at 20% divergence
        
        # Determine strength
        if abs(divergence_pct) >= 15:
            strength = SignalStrength.CONVICTION
        elif abs(divergence_pct) >= 10:
            strength = SignalStrength.STRONG
        elif abs(divergence_pct) >= 7:
            strength = SignalStrength.MEDIUM
        else:
            strength = SignalStrength.WEAK
        
        return Signal(
            id=f"div_{pm_condition_id}_{int(datetime.utcnow().timestamp())}",
            timestamp=datetime.utcnow(),
            signal_type=SignalType.PRICE_DIVERGENCE,
            market_id=pm_condition_id,
            market_name=f"PM:{pm_condition_id[:12]}.../KS:{kalshi_ticker}",
            outcome="YES" if direction.startswith("BUY") else "NO",
            strength=strength,
            confidence_score=confidence,
            source=self.name,
            current_price=entry_price,
            target_price=target_price,
            entry_threshold=entry_price,
            exit_threshold=target_price,
            metadata={
                "pm_condition_id": pm_condition_id,
                "kalshi_ticker": kalshi_ticker,
                "pm_price": pm_price,
                "kalshi_price": kalshi_price,
                "divergence_pct": divergence_pct,
                "target_platform": target_platform,
                "direction": direction
            },
            reasoning=f"{abs(divergence_pct):.1f}% price divergence detected. "
                     f"Polymarket: ${pm_price:.3f}, Kalshi: ${kalshi_price:.3f}. "
                     f"Expected convergence to ${target_price:.3f}",
            supporting_data={
                "historical_correlation": self._get_correlation(pm_condition_id, kalshi_ticker)
            }
        )
    
    def _get_correlation(self, pm_id: str, kalshi_ticker: str) -> float:
        """Calculate historical correlation from price history."""
        pair_key = f"{pm_id}:{kalshi_ticker}"
        history = self.price_history.get(pair_key, [])
        
        if len(history) < 10:
            return 0.85  # Default assumption
        
        # Simple correlation calculation
        pm_prices = [h["pm_price"] for h in history]
        kalshi_prices = [h["kalshi_price"] for h in history]
        
        try:
            import numpy as np
            correlation = np.corrcoef(pm_prices, kalshi_prices)[0, 1]
            return correlation if not np.isnan(correlation) else 0.85
        except:
            return 0.85


class DivergenceArbStrategy(Strategy):
    """
    Strategy: Trade price divergences between Polymarket and Kalshi.
    
    Similar to Clawdbot pattern:
    - Scan every X seconds
    - Compare prices
    - Signal when divergence > threshold
    - Execute on lagging platform
    """
    
    def __init__(self, config: ClawdbotConfig):
        super().__init__("DivergenceArb", config)
        
        # Connectors
        self.pm_connector = PolymarketConnector()
        self.kalshi_connector = KalshiConnector()
        
        # Detector
        self.detector = PriceDivergenceDetector(
            self.pm_connector,
            self.kalshi_connector,
            min_divergence_pct=5.0
        )
        
        self.add_detector(self.detector)
    
    def add_market_pair(self, pm_condition_id: str, kalshi_ticker: str):
        """Add a market pair to trade."""
        self.detector.add_market_pair(pm_condition_id, kalshi_ticker)
    
    async def run_cycle(self) -> List[Signal]:
        """Run one detection cycle."""
        return await self.detector.detect()

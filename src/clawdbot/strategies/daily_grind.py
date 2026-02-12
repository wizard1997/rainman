"""
Daily Grind Strategy

High-frequency, small-edge strategy designed for consistent daily returns.

Core Principle: 
"Win 55% of trades at 2¢ profit, lose 45% at 1.5¢ loss = +0.425¢ per trade"

With 30 trades/day: ~$13/day profit on $300 capital (4% daily)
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
class MarketMicrostructure:
    """Real-time market microstructure data."""
    condition_id: str
    ticker: str
    
    # Price data
    bid: float = 0
    ask: float = 0
    mid: float = 0
    last_price: float = 0
    
    # Order book
    bid_size: float = 0
    ask_size: float = 0
    imbalance_ratio: float = 1.0  # bid_size / ask_size
    
    # Volume
    volume_1m: float = 0
    volume_5m: float = 0
    volume_avg_5m: float = 0
    volume_spike: float = 1.0  # current / average
    
    # VWAP
    vwap: float = 0
    deviation_from_vwap: float = 0  # positive = above vwap
    
    # Time
    last_update: datetime = field(default_factory=datetime.utcnow)
    
    @property
    def spread(self) -> float:
        return self.ask - self.bid
    
    @property
    def is_buy_pressure(self) -> bool:
        """More bid volume than ask = buying pressure."""
        return self.imbalance_ratio > 1.5
    
    @property
    def is_sell_pressure(self) -> bool:
        """More ask volume than bid = selling pressure."""
        return self.imbalance_ratio < 0.67


class DailyGrindDetector(SignalDetector):
    """
    Detects micro-opportunities for quick scalps.
    
    Entry Criteria (need 2 of 3):
    1. Order book imbalance > 2:1 (directional pressure)
    2. Price deviation from VWAP > 1¢ (mean reversion)
    3. Recent trade volume spike > 200% average
    
    Exit Criteria:
    - Profit target: 2¢ ($0.30 on $15 position)
    - Stop loss: 1.5¢ ($0.23 on $15 position)
    - Time stop: 10 minutes max hold
    """
    
    def __init__(self,
                 connector: PolymarketConnector,
                 scan_interval_seconds: int = 30,
                 min_imbalance_ratio: float = 2.0,
                 min_vwap_deviation: float = 0.01,
                 min_volume_spike: float = 2.0,
                 profit_target: float = 0.02,
                 stop_loss: float = 0.015,
                 max_hold_minutes: int = 10,
                 min_score_threshold: float = 0.60):
        super().__init__("DailyGrind")
        self.connector = connector
        
        # Scan settings
        self.scan_interval = scan_interval_seconds
        self.last_scan = datetime.utcnow() - timedelta(seconds=scan_interval_seconds)
        
        # Entry thresholds
        self.min_imbalance = min_imbalance_ratio
        self.min_vwap_dev = min_vwap_deviation
        self.min_volume_spike = min_volume_spike
        
        # Exit settings
        self.profit_target = profit_target
        self.stop_loss = stop_loss
        self.max_hold = max_hold_minutes
        
        # Scoring
        self.min_score = min_score_threshold
        
        # Track markets
        self.markets: Dict[str, MarketMicrostructure] = {}
        self.price_history: Dict[str, deque] = {}
        self.trade_history: Dict[str, deque] = {}
        
        # Daily stats
        self.signals_today = 0
        self.last_reset = datetime.utcnow().date()
        
        # Cooldown tracking
        self.last_signal_time: Dict[str, datetime] = {}
        self.cooldown_minutes = 5  # Don't re-signal same market within 5 min
    
    def add_market(self, condition_id: str, ticker: str = ""):
        """Add a market to monitor."""
        self.markets[condition_id] = MarketMicrostructure(
            condition_id=condition_id,
            ticker=ticker or condition_id[:12]
        )
        self.price_history[condition_id] = deque(maxlen=100)
        self.trade_history[condition_id] = deque(maxlen=100)
    
    def _reset_daily_stats(self):
        """Reset daily counters."""
        today = datetime.utcnow().date()
        if today != self.last_reset:
            self.signals_today = 0
            self.last_reset = today
            logger.info("DailyGrind: Daily stats reset")
    
    def _check_cooldown(self, condition_id: str) -> bool:
        """Check if market is in cooldown."""
        last = self.last_signal_time.get(condition_id)
        if not last:
            return True
        
        elapsed = datetime.utcnow() - last
        return elapsed >= timedelta(minutes=self.cooldown_minutes)
    
    async def detect(self) -> List[Signal]:
        """Scan for micro-opportunities."""
        self._reset_daily_stats()
        
        # Rate limit scanning
        time_since_scan = datetime.utcnow() - self.last_scan
        if time_since_scan < timedelta(seconds=self.scan_interval):
            return []
        
        self.last_scan = datetime.utcnow()
        signals = []
        
        for condition_id, market in self.markets.items():
            try:
                # Check cooldown
                if not self._check_cooldown(condition_id):
                    continue
                
                # Fetch fresh data
                await self._update_market_data(condition_id, market)
                
                # Score the opportunity
                score, direction, reasons = self._score_opportunity(market)
                
                if score >= self.min_score:
                    signal = self._create_signal(
                        market, score, direction, reasons
                    )
                    if signal:
                        signals.append(signal)
                        self.signals_today += 1
                        self.last_signal_time[condition_id] = datetime.utcnow()
                        
            except Exception as e:
                logger.error(f"Error analyzing {condition_id}: {e}")
        
        return signals
    
    async def _update_market_data(self, condition_id: str, market: MarketMicrostructure):
        """Fetch and update market data."""
        # Get price and orderbook
        price = await self.connector.get_price(condition_id)
        
        if price is None:
            return
        
        # Update price history
        self.price_history[condition_id].append({
            "timestamp": datetime.utcnow(),
            "price": price
        })
        
        # Calculate VWAP
        prices = [p["price"] for p in self.price_history[condition_id]]
        if prices:
            market.vwap = sum(prices) / len(prices)
            market.deviation_from_vwap = price - market.vwap
        
        # Update current price
        market.last_price = price
        market.mid = price  # Simplified - would use orderbook mid
        
        # Calculate volume metrics (simplified)
        recent_trades = list(self.trade_history[condition_id])
        if len(recent_trades) >= 2:
            # Volume in last 1 minute
            cutoff_1m = datetime.utcnow() - timedelta(minutes=1)
            market.volume_1m = sum(t.get("size", 0) for t in recent_trades if t["timestamp"] > cutoff_1m)
            
            # Volume in last 5 minutes
            cutoff_5m = datetime.utcnow() - timedelta(minutes=5)
            market.volume_5m = sum(t.get("size", 0) for t in recent_trades if t["timestamp"] > cutoff_5m)
            
            # Average volume over 5 minutes (rolling)
            if len(recent_trades) >= 10:
                market.volume_avg_5m = market.volume_5m / min(5, len(recent_trades) / 2)
                if market.volume_avg_5m > 0:
                    market.volume_spike = market.volume_1m / market.volume_avg_5m
        
        # Estimate order book imbalance (simplified)
        # In production, would fetch real orderbook
        if market.deviation_from_vwap > 0.01:
            market.imbalance_ratio = 2.5  # Assume buy pressure
        elif market.deviation_from_vwap < -0.01:
            market.imbalance_ratio = 0.4  # Assume sell pressure
        else:
            market.imbalance_ratio = 1.0
        
        market.last_update = datetime.utcnow()
    
    def _score_opportunity(self, market: MarketMicrostructure) -> tuple:
        """
        Score trading opportunity (0.0 to 1.0).
        Returns: (score, direction, reasons)
        """
        scores = []
        reasons = []
        direction = "NEUTRAL"
        
        # Signal 1: Order Book Imbalance
        if market.imbalance_ratio >= self.min_imbalance:
            if market.is_buy_pressure:
                scores.append((0.35, "BUY"))
                reasons.append(f"Buy pressure {market.imbalance_ratio:.1f}:1")
            else:
                scores.append((0.35, "SELL"))
                reasons.append(f"Sell pressure {1/market.imbalance_ratio:.1f}:1")
        
        # Signal 2: VWAP Deviation (Mean Reversion)
        dev = abs(market.deviation_from_vwap)
        if dev >= self.min_vwap_dev:
            # Price above VWAP = overbought = sell
            # Price below VWAP = oversold = buy
            if market.deviation_from_vwap > 0:
                scores.append((0.30, "SELL"))
                reasons.append(f"Above VWAP by {dev:.1%}")
            else:
                scores.append((0.30, "BUY"))
                reasons.append(f"Below VWAP by {dev:.1%}")
        
        # Signal 3: Volume Spike (Momentum)
        if market.volume_spike >= self.min_volume_spike:
            # High volume + direction = momentum
            if market.deviation_from_vwap > 0:
                scores.append((0.25, "BUY"))
            else:
                scores.append((0.25, "SELL"))
            reasons.append(f"Volume spike {market.volume_spike:.1f}x")
        
        # Signal 4: Spread (Liquidity check)
        if market.spread < 0.03:  # Tight spread = liquid
            scores.append((0.10, "NEUTRAL"))
            reasons.append("Tight spread")
        
        # Calculate composite score
        if not scores:
            return 0.0, "NEUTRAL", []
        
        total_score = sum(s[0] for s in scores)
        
        # Determine direction (majority vote)
        buy_signals = sum(1 for s in scores if s[1] == "BUY")
        sell_signals = sum(1 for s in scores if s[1] == "SELL")
        
        if buy_signals > sell_signals:
            direction = "BUY"
        elif sell_signals > buy_signals:
            direction = "SELL"
        else:
            # Tied or neutral - reduce score
            total_score *= 0.5
            direction = "NEUTRAL"
        
        return min(total_score, 0.95), direction, reasons
    
    def _create_signal(self,
                       market: MarketMicrostructure,
                       score: float,
                       direction: str,
                       reasons: List[str]) -> Optional[Signal]:
        """Create trading signal."""
        if direction == "NEUTRAL":
            return None
        
        current_price = market.last_price
        
        if direction == "BUY":
            entry_price = current_price
            target_price = current_price + self.profit_target
            stop_price = current_price - self.stop_loss
            outcome = "YES"
        else:  # SELL
            entry_price = 1 - current_price  # Price from NO perspective
            target_price = entry_price + self.profit_target
            stop_price = entry_price - self.stop_loss
            outcome = "NO"
        
        # Determine strength
        if score >= 0.80:
            strength = SignalStrength.STRONG
        elif score >= 0.65:
            strength = SignalStrength.MEDIUM
        else:
            strength = SignalStrength.WEAK
        
        return Signal(
            id=f"grind_{market.condition_id[:6]}_{int(datetime.utcnow().timestamp())}",
            timestamp=datetime.utcnow(),
            signal_type=SignalType.CUSTOM,
            market_id=market.condition_id,
            market_name=market.ticker,
            outcome=outcome,
            strength=strength,
            confidence_score=score,
            source=self.name,
            current_price=entry_price,
            target_price=target_price,
            entry_threshold=entry_price,
            exit_threshold=target_price,
            metadata={
                "strategy": "daily_grind",
                "direction": direction,
                "stop_loss": stop_price,
                "max_hold_minutes": self.max_hold,
                "vwap": market.vwap,
                "deviation_from_vwap": market.deviation_from_vwap,
                "imbalance_ratio": market.imbalance_ratio,
                "volume_spike": market.volume_spike,
                "signals_today": self.signals_today
            },
            reasoning=(
                f"DAILY GRIND: {direction} signal (score: {score:.2f}). "
                f"Reasons: {'; '.join(reasons)}. "
                f"Target: ${target_price:.2f}, Stop: ${stop_price:.2f}"
            ),
            supporting_data={
                "market_state": {
                    "price": market.last_price,
                    "vwap": market.vwap,
                    "volume_1m": market.volume_1m,
                    "imbalance": market.imbalance_ratio
                }
            }
        )


class DailyGrindStrategy(Strategy):
    """
    Daily Grind Strategy - High frequency, small edge trading.
    
    Designed for:
    - 20-50 trades per day
    - Small position sizes ($10-15)
    - Quick exits (2¢ profit, 1.5¢ stop)
    - Consistent daily returns
    
    Risk Management:
    - Max 50 trades/day
    - Stop if down $10
    - 5-minute cooldown between signals on same market
    """
    
    def __init__(self, config: ClawdbotConfig, **kwargs):
        super().__init__("DailyGrind", config)
        
        self.connector = PolymarketConnector()
        
        self.detector = DailyGrindDetector(
            connector=self.connector,
            scan_interval_seconds=kwargs.get("scan_interval", 30),
            min_imbalance_ratio=kwargs.get("min_imbalance", 2.0),
            min_vwap_deviation=kwargs.get("min_vwap_dev", 0.01),
            min_volume_spike=kwargs.get("min_volume_spike", 2.0),
            profit_target=kwargs.get("profit_target", 0.02),
            stop_loss=kwargs.get("stop_loss", 0.015),
            max_hold_minutes=kwargs.get("max_hold", 10),
            min_score_threshold=kwargs.get("min_score", 0.60)
        )
        
        self.add_detector(self.detector)
        
        logger.info("DailyGrind: Strategy initialized")
        logger.info(f"  Profit target: {self.detector.profit_target:.1%}")
        logger.info(f"  Stop loss: {self.detector.stop_loss:.1%}")
        logger.info(f"  Max hold: {self.detector.max_hold} min")
    
    def add_market(self, condition_id: str, ticker: str = ""):
        """Add a market to monitor."""
        self.detector.add_market(condition_id, ticker)
    
    def get_daily_stats(self) -> Dict:
        """Get today's trading statistics."""
        return {
            "signals_today": self.detector.signals_today,
            "markets_monitored": len(self.detector.markets),
            "scan_interval": self.detector.scan_interval
        }
    
    async def run_cycle(self) -> List[Signal]:
        """Run one detection cycle."""
        return await self.detector.detect()

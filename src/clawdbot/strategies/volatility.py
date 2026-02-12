"""
Volatility Expansion Strategy

Buy straddles (YES + NO) before major events when you expect big moves.
"""
import logging
from typing import List, Optional, Dict, Tuple
from datetime import datetime, timedelta
from dataclasses import dataclass

from src.clawdbot.core import (
    Strategy, SignalDetector, Signal, SignalType,
    SignalStrength, ClawdbotConfig
)
from src.clawdbot.connectors.polymarket import PolymarketConnector

logger = logging.getLogger(__name__)


@dataclass
class Event:
    """Upcoming market-moving event."""
    name: str
    event_time: datetime
    affected_markets: List[str]  # condition_ids
    expected_volatility: float  # 0-1 scale


class VolatilityDetector(SignalDetector):
    """
    Detects opportunities to buy volatility before major events.
    
    Strategy:
    - Monitor calendar for high-impact events
    - Buy straddles (both YES and NO) when price is near 0.50
    - Exit after event when volatility collapses
    """
    
    def __init__(self,
                 connector: PolymarketConnector,
                 entry_window_hours: int = 4,
                 exit_window_hours: int = 2,
                 min_expected_move: float = 0.15,
                 price_neutral_zone: Tuple[float, float] = (0.30, 0.70)):
        super().__init__("VolatilityExpansion")
        self.connector = connector
        self.entry_window = timedelta(hours=entry_window_hours)
        self.exit_window = timedelta(hours=exit_window_hours)
        self.min_move = min_expected_move
        self.neutral_zone = price_neutral_zone
        
        self.events: List[Event] = []
        self.active_positions: Dict[str, datetime] = {}  # Track when we entered
    
    def add_event(self, event: Event):
        """Add an event to monitor."""
        self.events.append(event)
        logger.info(f"Added event: {event.name} at {event.event_time}")
    
    def load_events_calendar(self):
        """Load upcoming economic/political events."""
        now = datetime.utcnow()
        
        # Default events - would be loaded from API/calendar in production
        default_events = [
            Event(
                name="FOMC Rate Decision",
                event_time=now + timedelta(days=2),
                affected_markets=[],  # Would populate
                expected_volatility=0.8
            ),
            Event(
                name="CPI Release",
                event_time=now + timedelta(days=5),
                affected_markets=[],
                expected_volatility=0.7
            ),
        ]
        
        for event in default_events:
            if event.event_time > now:
                self.add_event(event)
    
    async def detect(self) -> List[Signal]:
        """Scan for volatility opportunities."""
        signals = []
        now = datetime.utcnow()
        
        for event in self.events:
            time_to_event = event.event_time - now
            
            # ENTRY PHASE: 4 hours before event
            if timedelta(0) < time_to_event <= self.entry_window:
                for market_id in event.affected_markets:
                    # Check if we haven't already entered
                    if market_id not in self.active_positions:
                        signal = await self._check_entry(market_id, event)
                        if signal:
                            signals.append(signal)
                            self.active_positions[market_id] = now
            
            # EXIT PHASE: 2 hours after event
            elif time_to_event < -self.exit_window:
                for market_id in event.affected_markets:
                    if market_id in self.active_positions:
                        signal = await self._create_exit_signal(market_id, event)
                        if signal:
                            signals.append(signal)
                            del self.active_positions[market_id]
        
        return signals
    
    async def _check_entry(self, market_id: str, event: Event) -> Optional[Signal]:
        """Check if market is good for volatility entry."""
        price = await self.connector.get_price(market_id)
        if price is None:
            return None
        
        # Want price in neutral zone (near 0.50 is ideal)
        if not (self.neutral_zone[0] <= price <= self.neutral_zone[1]):
            return None
        
        # Calculate how close to 0.50 (ideal straddle entry)
        distance_from_center = abs(price - 0.50)
        
        # Higher confidence when closer to center
        confidence = 0.95 - (distance_from_center * 2)
        
        return Signal(
            id=f"vol_{market_id[:8]}_{int(datetime.utcnow().timestamp())}",
            timestamp=datetime.utcnow(),
            signal_type=SignalType.NEWS_DRIVEN,
            market_id=market_id,
            market_name=event.name,
            outcome="STRADDLE",  # Buy both YES and NO
            strength=SignalStrength.STRONG if confidence > 0.85 else SignalStrength.MEDIUM,
            confidence_score=confidence,
            source=self.name,
            current_price=price,
            target_price=0.85,  # One side will win big
            entry_threshold=price,
            exit_threshold=0.85,
            metadata={
                "strategy": "volatility",
                "event_name": event.name,
                "event_time": event.event_time.isoformat(),
                "time_to_event_hours": (event.event_time - datetime.utcnow()).total_seconds() / 3600,
                "expected_volatility": event.expected_volatility,
                "trade_type": "straddle",
                "hold_until": (event.event_time + self.exit_window).isoformat()
            },
            reasoning=f"VOLATILITY EXPANSION: {event.name} in {(event.event_time - datetime.utcnow()).total_seconds() / 3600:.1f}h. "
                     f"Market at {price:.0%} is ideal straddle entry. "
                     f"Expected move: {event.expected_volatility:.0%}",
            supporting_data={
                "event_details": {
                    "name": event.name,
                    "time": event.event_time.isoformat(),
                    "affected_markets": len(event.affected_markets)
                }
            }
        )
    
    async def _create_exit_signal(self, market_id: str, event: Event) -> Optional[Signal]:
        """Create exit signal after event."""
        price = await self.connector.get_price(market_id)
        if price is None:
            return None
        
        # Determine which side won
        if price > 0.70:
            winner = "YES"
            pnl = price - 0.50  # Approximate
        elif price < 0.30:
            winner = "NO"
            pnl = (1 - price) - 0.50
        else:
            winner = "UNCERTAIN"
            pnl = 0
        
        return Signal(
            id=f"vol_exit_{market_id[:8]}_{int(datetime.utcnow().timestamp())}",
            timestamp=datetime.utcnow(),
            signal_type=SignalType.NEWS_DRIVEN,
            market_id=market_id,
            market_name=event.name,
            outcome=winner,
            strength=SignalStrength.STRONG,
            confidence_score=0.90,
            source=self.name,
            current_price=price,
            target_price=price,
            entry_threshold=price,
            exit_threshold=price,
            metadata={
                "strategy": "volatility_exit",
                "event_name": event.name,
                "trade_type": "close_straddle",
                "winner_side": winner,
                "estimated_pnl": pnl
            },
            reasoning=f"VOLATILITY COLLAPSE: {event.name} resolved. "
                     f"Winner: {winner} side. Exit straddle to capture profits.",
            supporting_data={}
        )


class VolatilityStrategy(Strategy):
    """Volatility Expansion Strategy."""
    
    def __init__(self, config: ClawdbotConfig, **kwargs):
        super().__init__("VolatilityExpansion", config)
        
        self.connector = PolymarketConnector()
        
        self.detector = VolatilityDetector(
            connector=self.connector,
            entry_window_hours=kwargs.get("entry_window", 4),
            exit_window_hours=kwargs.get("exit_window", 2),
            min_expected_move=kwargs.get("min_move", 0.15)
        )
        
        self.add_detector(self.detector)
        
        # Load events
        self.detector.load_events_calendar()
    
    def add_event(self, name: str, event_time: datetime, markets: List[str], volatility: float = 0.7):
        """Add custom event."""
        event = Event(
            name=name,
            event_time=event_time,
            affected_markets=markets,
            expected_volatility=volatility
        )
        self.detector.add_event(event)
    
    async def run_cycle(self) -> List[Signal]:
        return await self.detector.detect()

"""Alert-only executor - sends notifications but doesn't trade."""
import logging
from typing import Optional, Callable, List
from datetime import datetime

from src.clawdbot.core import ExecutionEngine, Signal, Position, ClawdbotConfig

logger = logging.getLogger(__name__)


class AlertExecutor(ExecutionEngine):
    """
    Alert-only executor.
    
    Sends signals to webhooks/Discord/etc without executing trades.
    Good for monitoring without risk.
    """
    
    def __init__(self, config: ClawdbotConfig):
        super().__init__("AlertExecutor", config)
        self.handlers: List[Callable] = []
    
    def add_handler(self, handler: Callable):
        """Add an alert handler."""
        self.handlers.append(handler)
    
    async def can_execute(self, signal: Signal) -> bool:
        """Always can alert."""
        return True
    
    async def execute(self, signal: Signal) -> Optional[Position]:
        """Send alert instead of trading."""
        alert_data = {
            "timestamp": datetime.utcnow().isoformat(),
            "type": "SIGNAL",
            "signal": signal.to_dict(),
            "action": "WOULD_BUY",
            "platform": signal.metadata.get("target_platform", "unknown"),
            "price": signal.current_price,
            "size_suggestion": 10.0  # Suggested $10 position
        }
        
        for handler in self.handlers:
            try:
                await handler(alert_data)
            except Exception as e:
                logger.error(f"Alert handler error: {e}")
        
        logger.info(f"🔔 ALERT SENT: {signal.market_name} @ ${signal.current_price:.3f}")
        
        # Return None since we didn't actually create a position
        return None
    
    async def close_position(self, position: Position, reason: str) -> bool:
        """No-op for alert mode."""
        return True

"""Paper trading executor - simulates trades without real money."""
import logging
from typing import Optional
from datetime import datetime
import uuid

from src.clawdbot.core import ExecutionEngine, Signal, Position, ClawdbotConfig

logger = logging.getLogger(__name__)


class PaperExecutor(ExecutionEngine):
    """
    Paper trading executor.
    
    Simulates trades and tracks P&L without real execution.
    Perfect for testing strategies.
    """
    
    def __init__(self, config: ClawdbotConfig):
        super().__init__("PaperExecutor", config)
        self.trades = []
        self.positions = {}
        self.cash = config.initial_capital
        self.initial_capital = config.initial_capital
    
    async def can_execute(self, signal: Signal) -> bool:
        """Check if we have enough capital."""
        position_size = min(
            self.config.max_position_size,
            self.cash * 0.2  # Max 20% per position
        )
        return position_size >= 1.0  # Minimum $1 position
    
    async def execute(self, signal: Signal) -> Optional[Position]:
        """Simulate executing a signal."""
        position_size = min(
            self.config.max_position_size,
            self.cash * 0.2
        )
        
        # For $10 paper trading
        if position_size > 10:
            position_size = 10
        
        shares = position_size / signal.current_price
        cost = shares * signal.current_price
        
        position = Position(
            id=str(uuid.uuid4())[:8],
            market_id=signal.market_id,
            outcome=signal.outcome,
            side="BUY",
            size=shares,
            entry_price=signal.current_price,
            entry_time=datetime.utcnow(),
            current_price=signal.current_price,
            unrealized_pnl=0.0,
            target_exit_price=signal.exit_threshold,
            stop_loss_price=signal.current_price * 0.7,  # 30% stop loss
            signal_id=signal.id,
            metadata={
                "paper": True,
                "platform": signal.metadata.get("target_platform", "unknown")
            }
        )
        
        self.cash -= cost
        self.positions[position.id] = position
        
        self.trades.append({
            "action": "OPEN",
            "position_id": position.id,
            "market": signal.market_name,
            "size": shares,
            "price": signal.current_price,
            "cost": cost,
            "cash_remaining": self.cash
        })
        
        logger.info(f"📊 PAPER TRADE: {signal.market_name} | "
                   f"Size: ${cost:.2f} | Cash: ${self.cash:.2f}")
        
        return position
    
    async def close_position(self, position: Position, reason: str) -> bool:
        """Simulate closing a position."""
        if position.id not in self.positions:
            return False
        
        # Calculate P&L
        exit_value = position.size * position.current_price
        entry_value = position.size * position.entry_price
        pnl = exit_value - entry_value
        
        position.exit_price = position.current_price
        position.exit_time = datetime.utcnow()
        position.realized_pnl = pnl
        position.status = "CLOSED"
        
        self.cash += exit_value
        
        self.trades.append({
            "action": "CLOSE",
            "position_id": position.id,
            "exit_price": position.current_price,
            "pnl": pnl,
            "reason": reason,
            "cash": self.cash
        })
        
        logger.info(f"📊 PAPER CLOSE: {position.id} | "
                   f"P&L: ${pnl:+.2f} ({pnl/entry_value*100:+.1f}%) | "
                   f"Reason: {reason}")
        
        return True
    
    def get_portfolio_value(self) -> float:
        """Get total portfolio value."""
        positions_value = sum(
            p.size * p.current_price 
            for p in self.positions.values() 
            if p.status == "OPEN"
        )
        return self.cash + positions_value
    
    def get_stats(self) -> dict:
        """Get trading statistics."""
        closed = [p for p in self.positions.values() if p.status == "CLOSED"]
        winners = [p for p in closed if (p.realized_pnl or 0) > 0]
        
        total_pnl = self.get_portfolio_value() - self.initial_capital
        
        return {
            "initial_capital": self.initial_capital,
            "cash": self.cash,
            "portfolio_value": self.get_portfolio_value(),
            "total_pnl": total_pnl,
            "total_return_pct": (total_pnl / self.initial_capital) * 100,
            "total_trades": len(closed),
            "winners": len(winners),
            "losers": len(closed) - len(winners),
            "win_rate": len(winners) / len(closed) if closed else 0,
            "open_positions": len([p for p in self.positions.values() if p.status == "OPEN"])
        }

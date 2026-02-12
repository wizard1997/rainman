"""Paper trading simulation for copy-trading strategies."""
import logging
from typing import List, Dict, Optional
from datetime import datetime, timedelta
from dataclasses import dataclass, field
from enum import Enum

from sqlalchemy.orm import Session
from sqlalchemy import func

from src.models import Trader, Trade, PositionSnapshot, TradeSide, TradeStatus

logger = logging.getLogger(__name__)


class CopyStrategy(Enum):
    """Copy trading strategies."""
    IMMEDIATE = "immediate"      # Copy at same price (impossible in reality)
    SLIPPAGE_1PCT = "slippage_1" # Copy with 1% slippage
    SLIPPAGE_2PCT = "slippage_2" # Copy with 2% slippage
    DELAY_30S = "delay_30s"      # Copy 30 seconds later
    DELAY_60S = "delay_60s"      # Copy 60 seconds later


@dataclass
class PaperPosition:
    """A paper trading position."""
    market_id: str
    asset_id: str
    outcome: str
    side: TradeSide
    size: float
    entry_price: float
    entry_time: datetime
    copied_from: str  # Wallet address of trader we copied
    
    # Current state
    current_price: float = 0
    unrealized_pnl: float = 0
    percent_pnl: float = 0
    is_open: bool = True
    
    # Exit info
    exit_price: Optional[float] = None
    exit_time: Optional[datetime] = None
    realized_pnl: Optional[float] = None
    close_reason: Optional[str] = None


@dataclass
class PaperPortfolio:
    """Paper trading portfolio state."""
    initial_capital: float = 10000.0
    cash: float = 10000.0
    positions: List[PaperPosition] = field(default_factory=list)
    
    # Statistics
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    total_pnl: float = 0
    max_drawdown: float = 0
    
    @property
    def total_value(self) -> float:
        """Total portfolio value (cash + positions)."""
        positions_value = sum(
            p.size * p.current_price for p in self.positions if p.is_open
        )
        return self.cash + positions_value
    
    @property
    def total_return_pct(self) -> float:
        """Total return percentage."""
        if self.initial_capital == 0:
            return 0
        return (self.total_value - self.initial_capital) / self.initial_capital * 100


class PaperTrader:
    """
    Paper trading simulator for copy trading.
    
    Simulates what would happen if you copied a trader's moves
    with various slippage and delay assumptions.
    """
    
    def __init__(
        self,
        db: Session,
        strategy: CopyStrategy = CopyStrategy.SLIPPAGE_2PCT,
        allocation_pct: float = 0.1,  # Use 10% of portfolio per trade
        max_positions: int = 10
    ):
        self.db = db
        self.strategy = strategy
        self.allocation_pct = allocation_pct
        self.max_positions = max_positions
        self.portfolio = PaperPortfolio()
        self.trade_log: List[Dict] = []
    
    def reset(self, initial_capital: float = 10000.0):
        """Reset the simulation."""
        self.portfolio = PaperPortfolio(initial_capital=initial_capital)
        self.trade_log = []
    
    def simulate_copy_trade(
        self,
        trader_wallet: str,
        market_id: str,
        side: TradeSide,
        size: float,
        price: float,
        timestamp: datetime,
        market_title: str = ""
    ) -> Optional[PaperPosition]:
        """
        Simulate copying a trade.
        
        Returns the paper position if trade was executed.
        """
        # Check if we can open more positions
        open_positions = [p for p in self.portfolio.positions if p.is_open]
        if len(open_positions) >= self.max_positions:
            logger.debug(f"Max positions ({self.max_positions}) reached, skipping trade")
            return None
        
        # Calculate position size based on allocation
        allocation = self.portfolio.total_value * self.allocation_pct
        
        # Calculate slippage
        if self.strategy == CopyStrategy.SLIPPAGE_1PCT:
            slippage = 0.01
        elif self.strategy == CopyStrategy.SLIPPAGE_2PCT:
            slippage = 0.02
        else:
            slippage = 0.0
        
        # Adjust price for slippage (worse price for buyer)
        if side == TradeSide.BUY:
            fill_price = price * (1 + slippage)
        else:
            fill_price = price * (1 - slippage)
        
        # Calculate how many shares we can buy
        shares = allocation / fill_price if fill_price > 0 else 0
        
        # Check if we have enough cash
        cost = shares * fill_price
        if cost > self.portfolio.cash:
            logger.debug(f"Insufficient cash ({self.portfolio.cash:.2f}) for trade ({cost:.2f})")
            return None
        
        # Create position
        position = PaperPosition(
            market_id=market_id,
            asset_id="",  # Would need to fetch
            outcome="",   # Would need to fetch
            side=side,
            size=shares,
            entry_price=fill_price,
            entry_time=timestamp,
            copied_from=trader_wallet,
            current_price=fill_price
        )
        
        # Update portfolio
        self.portfolio.cash -= cost
        self.portfolio.positions.append(position)
        self.portfolio.total_trades += 1
        
        # Log trade
        self.trade_log.append({
            "timestamp": timestamp,
            "action": "OPEN",
            "trader": trader_wallet,
            "market": market_title or market_id,
            "side": side.value,
            "shares": shares,
            "price": fill_price,
            "cost": cost
        })
        
        logger.info(f"📊 Paper trade: {side.value} {shares:.2f} shares @ {fill_price:.4f}")
        
        return position
    
    def close_position(
        self,
        position: PaperPosition,
        exit_price: float,
        exit_time: datetime,
        reason: str = "copy_close"
    ):
        """Close a paper position."""
        if not position.is_open:
            return
        
        # Calculate P&L
        exit_value = position.size * exit_price
        entry_value = position.size * position.entry_price
        
        if position.side == TradeSide.BUY:
            pnl = exit_value - entry_value
        else:  # SELL (short)
            pnl = entry_value - exit_value
        
        # Update position
        position.is_open = False
        position.exit_price = exit_price
        position.exit_time = exit_time
        position.realized_pnl = pnl
        position.close_reason = reason
        
        # Update portfolio
        self.portfolio.cash += exit_value
        self.portfolio.total_pnl += pnl
        
        if pnl > 0:
            self.portfolio.winning_trades += 1
        else:
            self.portfolio.losing_trades += 1
        
        # Log trade
        self.trade_log.append({
            "timestamp": exit_time,
            "action": "CLOSE",
            "market": position.market_id,
            "exit_price": exit_price,
            "pnl": pnl,
            "reason": reason
        })
        
        logger.info(f"📊 Paper close: P&L ${pnl:.2f} ({pnl/entry_value*100:.1f}%)")
    
    def simulate_copying_trader(
        self,
        trader_wallet: str,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None
    ) -> PaperPortfolio:
        """
        Simulate copying a specific trader over a time period.
        
        This is the main method for backtesting copy-trading strategies.
        """
        # Get trader's historical trades
        query = self.db.query(Trade).filter(
            Trade.trader_id == trader_wallet
        )
        
        if start_date:
            query = query.filter(Trade.entry_time >= start_date)
        if end_date:
            query = query.filter(Trade.entry_time <= end_date)
        
        trades = query.order_by(Trade.entry_time.asc()).all()
        
        logger.info(f"Simulating {len(trades)} trades from {trader_wallet[:12]}...")
        
        # Track which positions we've opened
        open_positions: Dict[str, PaperPosition] = {}  # market_id -> position
        
        for trade in trades:
            if trade.side == TradeSide.BUY and trade.status != TradeStatus.CLOSED:
                # Open a copy position
                position = self.simulate_copy_trade(
                    trader_wallet=trader_wallet,
                    market_id=trade.market_id,
                    side=TradeSide.BUY,
                    size=trade.size,
                    price=trade.entry_price,
                    timestamp=trade.entry_time,
                    market_title=trade.market_title or ""
                )
                
                if position:
                    open_positions[trade.market_id] = position
            
            elif trade.side == TradeSide.SELL or trade.status == TradeStatus.CLOSED:
                # Close our copy position if we have one
                if trade.market_id in open_positions:
                    exit_price = trade.exit_price or trade.entry_price
                    self.close_position(
                        position=open_positions[trade.market_id],
                        exit_price=exit_price,
                        exit_time=trade.exit_time or trade.entry_time,
                        reason="trader_closed"
                    )
                    del open_positions[trade.market_id]
        
        return self.portfolio
    
    def get_performance_summary(self) -> Dict:
        """Get a summary of paper trading performance."""
        closed_positions = [p for p in self.portfolio.positions if not p.is_open]
        
        if not closed_positions:
            return {
                "message": "No completed trades yet",
                "total_trades": 0
            }
        
        returns = [(p.realized_pnl or 0) / (p.size * p.entry_price) * 100 
                   for p in closed_positions]
        
        return {
            "strategy": self.strategy.value,
            "initial_capital": self.portfolio.initial_capital,
            "current_value": self.portfolio.total_value,
            "total_return_pct": self.portfolio.total_return_pct,
            "total_pnl": self.portfolio.total_pnl,
            "total_trades": self.portfolio.total_trades,
            "winning_trades": self.portfolio.winning_trades,
            "losing_trades": self.portfolio.losing_trades,
            "win_rate": self.portfolio.winning_trades / len(closed_positions) if closed_positions else 0,
            "avg_return_per_trade": sum(returns) / len(returns) if returns else 0,
            "open_positions": len([p for p in self.portfolio.positions if p.is_open])
        }


class MultiTraderPaperSimulation:
    """
    Simulate copying multiple traders with different allocations.
    """
    
    def __init__(self, db: Session):
        self.db = db
        self.simulations: Dict[str, PaperTrader] = {}
    
    def add_trader(
        self,
        wallet_address: str,
        allocation_pct: float = 0.1,
        strategy: CopyStrategy = CopyStrategy.SLIPPAGE_2PCT
    ):
        """Add a trader to the multi-trader simulation."""
        self.simulations[wallet_address] = PaperTrader(
            db=self.db,
            strategy=strategy,
            allocation_pct=allocation_pct
        )
    
    def run_simulation(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None
    ) -> Dict[str, PaperPortfolio]:
        """Run simulation for all configured traders."""
        results = {}
        
        for wallet, simulator in self.simulations.items():
            logger.info(f"Running simulation for {wallet[:12]}...")
            portfolio = simulator.simulate_copying_trader(
                trader_wallet=wallet,
                start_date=start_date,
                end_date=end_date
            )
            results[wallet] = portfolio
        
        return results
    
    def get_combined_summary(self) -> Dict:
        """Get combined performance across all traders."""
        combined_pnl = 0
        combined_trades = 0
        combined_wins = 0
        combined_losses = 0
        
        for wallet, simulator in self.simulations.items():
            summary = simulator.get_performance_summary()
            combined_pnl += summary.get("total_pnl", 0)
            combined_trades += summary.get("total_trades", 0)
            combined_wins += summary.get("winning_trades", 0)
            combined_losses += summary.get("losing_trades", 0)
        
        return {
            "total_traders": len(self.simulations),
            "combined_pnl": combined_pnl,
            "total_trades": combined_trades,
            "winning_trades": combined_wins,
            "losing_trades": combined_losses,
            "win_rate": combined_wins / combined_trades if combined_trades > 0 else 0
        }

"""Trade reconstruction from position snapshots."""
import logging
from typing import List, Optional, Dict, Tuple
from datetime import datetime

from sqlalchemy.orm import Session

from src.models import Trader, PositionSnapshot, Trade, TradeSide, TradeStatus

logger = logging.getLogger(__name__)


class TradeReconstructor:
    """
    Reconstruct individual trades from position snapshots.
    
    This is computationally intensive and creates derived data that's
    hard for competitors to replicate.
    """
    
    def __init__(self, db: Session):
        self.db = db
    
    def reconstruct_trades_for_trader(
        self,
        wallet_address: str,
        lookback_days: int = 90
    ) -> int:
        """
        Reconstruct trades from position history.
        
        Returns number of new trades identified.
        """
        # Get all position snapshots for trader, ordered by time
        snapshots = self.db.query(PositionSnapshot).filter(
            PositionSnapshot.trader_id == wallet_address
        ).order_by(PositionSnapshot.snapshot_time.asc()).all()
        
        if len(snapshots) < 2:
            logger.debug(f"Not enough snapshots for {wallet_address[:10]}...")
            return 0
        
        # Group by market
        market_snapshots: Dict[str, List[PositionSnapshot]] = {}
        for snap in snapshots:
            if snap.market_id not in market_snapshots:
                market_snapshots[snap.market_id] = []
            market_snapshots[snap.market_id].append(snap)
        
        new_trades = 0
        
        for market_id, market_snaps in market_snapshots.items():
            trades = self._reconstruct_market_trades(wallet_address, market_id, market_snaps)
            
            for trade in trades:
                # Check if trade already exists
                existing = self.db.query(Trade).filter(
                    Trade.trader_id == wallet_address,
                    Trade.market_id == market_id,
                    Trade.entry_time == trade.entry_time
                ).first()
                
                if not existing:
                    self.db.add(trade)
                    new_trades += 1
        
        self.db.commit()
        logger.info(f"Reconstructed {new_trades} new trades for {wallet_address[:10]}...")
        return new_trades
    
    def _reconstruct_market_trades(
        self,
        wallet_address: str,
        market_id: str,
        snapshots: List[PositionSnapshot]
    ) -> List[Trade]:
        """
        Reconstruct trades for a single market.
        
        Logic:
        1. Position increases = new buy trades
        2. Position decreases = partial closes
        3. Position goes to 0 = full close
        """
        trades = []
        
        # Track open positions (like a FIFO queue)
        open_positions: List[Dict] = []  # {size, price, entry_time}
        
        for i, snapshot in enumerate(snapshots):
            current_size = snapshot.size
            current_price = snapshot.avg_price
            
            if i == 0:
                # First snapshot - assume entire position is a new trade
                if current_size > 0:
                    open_positions.append({
                        "size": current_size,
                        "price": current_price,
                        "time": snapshot.snapshot_time
                    })
                continue
            
            prev_snapshot = snapshots[i - 1]
            prev_size = prev_snapshot.size
            
            size_change = current_size - prev_size
            
            if size_change > 0:
                # Position increased - new buy
                open_positions.append({
                    "size": size_change,
                    "price": current_price,
                    "time": snapshot.snapshot_time
                })
                
                # Create trade record for the buy
                trade = Trade(
                    trader_id=wallet_address,
                    market_id=market_id,
                    asset_id=snapshot.asset_id,
                    side=TradeSide.BUY,
                    outcome=snapshot.outcome,
                    size=size_change,
                    entry_price=current_price,
                    entry_time=snapshot.snapshot_time,
                    status=TradeStatus.OPEN,
                    market_title=snapshot.market_title,
                    event_slug=snapshot.event_slug
                )
                trades.append(trade)
            
            elif size_change < 0:
                # Position decreased - partial or full close
                size_to_close = abs(size_change)
                
                while size_to_close > 0 and open_positions:
                    position = open_positions[0]
                    
                    if position["size"] <= size_to_close:
                        # Close entire position
                        closed_size = position["size"]
                        open_positions.pop(0)
                    else:
                        # Close partial position
                        closed_size = size_to_close
                        position["size"] -= closed_size
                    
                    size_to_close -= closed_size
                    
                    # Calculate P&L for this close
                    entry_value = closed_size * position["price"]
                    exit_value = closed_size * current_price
                    pnl = exit_value - entry_value
                    percent_return = (current_price - position["price"]) / position["price"] if position["price"] > 0 else 0
                    
                    hold_duration = (snapshot.snapshot_time - position["time"]).total_seconds() / 3600
                    
                    # Create trade record for the sell
                    trade = Trade(
                        trader_id=wallet_address,
                        market_id=market_id,
                        asset_id=snapshot.asset_id,
                        side=TradeSide.SELL,
                        outcome=snapshot.outcome,
                        size=closed_size,
                        entry_price=position["price"],
                        exit_price=current_price,
                        realized_pnl=pnl,
                        percent_return=percent_return * 100,
                        entry_time=position["time"],
                        exit_time=snapshot.snapshot_time,
                        hold_duration_hours=hold_duration,
                        status=TradeStatus.CLOSED,
                        market_title=snapshot.market_title,
                        event_slug=snapshot.event_slug
                    )
                    trades.append(trade)
        
        return trades
    
    def reconstruct_all_traders(self) -> int:
        """Reconstruct trades for all tracked traders."""
        traders = self.db.query(Trader).filter(Trader.is_tracked == True).all()
        
        total_new_trades = 0
        
        for trader in traders:
            try:
                new_trades = self.reconstruct_trades_for_trader(trader.wallet_address)
                total_new_trades += new_trades
            except Exception as e:
                logger.error(f"Failed to reconstruct trades for {trader.wallet_address}: {e}")
        
        logger.info(f"Total new trades reconstructed: {total_new_trades}")
        return total_new_trades

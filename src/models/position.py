"""Position snapshot model."""
from datetime import datetime

from sqlalchemy import Column, String, DateTime, Float, Integer, ForeignKey
from sqlalchemy.orm import relationship

from src.db.database import Base


class PositionSnapshot(Base):
    """Snapshot of a trader's position at a point in time."""
    
    __tablename__ = "position_snapshots"
    
    id = Column(Integer, primary_key=True)
    trader_id = Column(String(42), ForeignKey("traders.wallet_address"), index=True)
    market_id = Column(String(100), nullable=False, index=True)
    
    # Position details
    asset_id = Column(String(100), nullable=False)  # Token identifier
    outcome = Column(String(50), nullable=False)  # 'Yes' or 'No'
    size = Column(Float, nullable=False)  # Number of shares
    avg_price = Column(Float, nullable=False)  # Average entry price (0-1)
    
    # P&L (as provided by Polymarket)
    initial_value = Column(Float, nullable=True)
    current_value = Column(Float, nullable=True)
    realized_pnl = Column(Float, nullable=True)
    unrealized_pnl = Column(Float, nullable=True)
    total_pnl = Column(Float, nullable=True)  # realized + unrealized
    percent_pnl = Column(Float, nullable=True)
    
    # Current market price at snapshot
    cur_price = Column(Float, nullable=True)
    
    # Market metadata
    market_title = Column(String(500), nullable=True)
    event_slug = Column(String(200), nullable=True)
    end_date = Column(DateTime(timezone=True), nullable=True)
    
    # Is this position closed/resolved?
    is_closed = Column(Integer, default=0)  # 0 = open, 1 = closed, 2 = redeemed
    
    # Snapshot timestamp
    snapshot_time = Column(DateTime(timezone=True), default=datetime.utcnow, index=True)
    
    # Relationship
    trader = relationship("Trader", back_populates="positions")
    
    def __repr__(self):
        return f"<Position {self.market_id[:20]}... size={self.size} @ {self.avg_price}>"

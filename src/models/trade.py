"""Trade model (reconstructed from position changes)."""
from datetime import datetime

from sqlalchemy import Column, String, DateTime, Float, Integer, ForeignKey, Enum
from sqlalchemy.orm import relationship
import enum

from src.db.database import Base


class TradeSide(str, enum.Enum):
    BUY = "BUY"
    SELL = "SELL"


class TradeStatus(str, enum.Enum):
    OPEN = "OPEN"      # Position still held
    CLOSED = "CLOSED"  # Position exited


class Trade(Base):
    """Reconstructed trade from position snapshots."""
    
    __tablename__ = "trades"
    
    id = Column(Integer, primary_key=True)
    trader_id = Column(String(42), ForeignKey("traders.wallet_address"), index=True)
    
    # Trade details
    market_id = Column(String(100), nullable=False, index=True)
    asset_id = Column(String(100), nullable=False)
    side = Column(Enum(TradeSide), nullable=False)
    outcome = Column(String(50), nullable=False)  # 'Yes' or 'No'
    
    # Size and price
    size = Column(Float, nullable=False)
    entry_price = Column(Float, nullable=False)
    exit_price = Column(Float, nullable=True)  # Null if still open
    
    # Calculated P&L
    realized_pnl = Column(Float, nullable=True)
    percent_return = Column(Float, nullable=True)
    
    # Timing
    entry_time = Column(DateTime(timezone=True), nullable=False, index=True)
    exit_time = Column(DateTime(timezone=True), nullable=True)
    hold_duration_hours = Column(Float, nullable=True)
    
    # Status
    status = Column(Enum(TradeStatus), default=TradeStatus.OPEN)
    
    # Market context
    market_title = Column(String(500), nullable=True)
    event_slug = Column(String(200), nullable=True)
    category = Column(String(50), nullable=True)  # Politics, Crypto, etc.
    
    # Metadata
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    
    # Relationship
    trader = relationship("Trader", back_populates="trades")
    
    def __repr__(self):
        return f"<Trade {self.side.value} {self.size} {self.outcome} @ {self.entry_price}>"

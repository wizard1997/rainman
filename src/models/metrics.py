"""Trader performance metrics."""
from datetime import datetime

from sqlalchemy import Column, String, DateTime, Float, Integer, ForeignKey
from sqlalchemy.orm import relationship

from src.db.database import Base


class TraderMetrics(Base):
    """Calculated performance metrics for a trader over a time period."""
    
    __tablename__ = "trader_metrics"
    
    id = Column(Integer, primary_key=True)
    trader_id = Column(String(42), ForeignKey("traders.wallet_address"), index=True)
    
    # Time period
    time_period = Column(String(20), nullable=False)  # '7d', '30d', '90d', 'all'
    calculated_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    
    # Returns
    total_pnl = Column(Float, default=0)
    realized_pnl = Column(Float, default=0)
    unrealized_pnl = Column(Float, default=0)
    percent_return = Column(Float, nullable=True)
    
    # Risk metrics
    sharpe_ratio = Column(Float, nullable=True)  # Risk-adjusted return
    max_drawdown = Column(Float, nullable=True)  # Max peak-to-trough decline
    volatility = Column(Float, nullable=True)    # Standard deviation of returns
    
    # Activity metrics
    total_trades = Column(Integer, default=0)
    winning_trades = Column(Integer, default=0)
    losing_trades = Column(Integer, default=0)
    win_rate = Column(Float, nullable=True)  # 0-1
    
    # Trade quality
    avg_trade_return = Column(Float, nullable=True)
    avg_winning_trade = Column(Float, nullable=True)
    avg_losing_trade = Column(Float, nullable=True)
    profit_factor = Column(Float, nullable=True)  # Gross profit / gross loss
    
    # Timing
    avg_hold_time_hours = Column(Float, nullable=True)
    
    # Categories
    best_category = Column(String(50), nullable=True)
    category_breakdown = Column(String(1000), nullable=True)  # JSON string
    
    # Alpha score (proprietary)
    alpha_score = Column(Float, nullable=True)
    alpha_rank = Column(Integer, nullable=True)
    
    # Relationship
    trader = relationship("Trader", back_populates="metrics")
    
    def __repr__(self):
        return f"<Metrics {self.trader_id[:10]}... {self.time_period} alpha={self.alpha_score}>"

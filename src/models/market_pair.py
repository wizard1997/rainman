"""Market pair model for cross-platform arbitrage."""
from datetime import datetime

from sqlalchemy import Column, String, DateTime, Float, Integer, Boolean, Text

from src.db.database import Base


class MarketPair(Base):
    """
    Maps Polymarket markets to Kalshi markets for arbitrage tracking.
    """
    
    __tablename__ = "market_pairs"
    
    id = Column(Integer, primary_key=True)
    
    # Polymarket side
    pm_condition_id = Column(String(100), nullable=False, index=True, unique=True)
    pm_market_title = Column(String(500), nullable=True)
    pm_event_ticker = Column(String(100), nullable=True)
    
    # Kalshi side
    kalshi_ticker = Column(String(100), nullable=False, index=True)
    kalshi_market_title = Column(String(500), nullable=True)
    
    # Correlation tracking
    correlation_score = Column(Float, default=0.85)  # Historical correlation
    last_divergence_pct = Column(Float, nullable=True)
    last_divergence_time = Column(DateTime(timezone=True), nullable=True)
    
    # Trading parameters
    is_active = Column(Boolean, default=True)
    category = Column(String(50), nullable=True)  # politics, economics, weather, etc.
    
    # Liquidity
    pm_volume_24h = Column(Float, nullable=True)
    kalshi_volume_24h = Column(Float, nullable=True)
    liquidity_rating = Column(String(20), default="medium")  # low, medium, high
    
    # Metadata
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    
    def __repr__(self):
        return f"<MarketPair {self.pm_condition_id[:12]}... <-> {self.kalshi_ticker}>"

"""Trader model."""
from datetime import datetime
from typing import Optional

from sqlalchemy import Column, String, DateTime, Float, Integer, Boolean, Text
from sqlalchemy.orm import relationship

from src.db.database import Base


class Trader(Base):
    """Polymarket trader profile."""
    
    __tablename__ = "traders"
    
    wallet_address = Column(String(42), primary_key=True, index=True)
    username = Column(String(100), nullable=True)
    
    # Profile info
    profile_image_url = Column(String(500), nullable=True)
    bio = Column(Text, nullable=True)
    twitter_username = Column(String(50), nullable=True)
    is_verified = Column(Boolean, default=False)
    
    # First seen
    first_seen_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    last_seen_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    
    # Tracking status
    is_tracked = Column(Boolean, default=True)
    track_reason = Column(String(50), nullable=True)  # 'leaderboard', 'manual', 'top_performer'
    
    # Calculated metrics (cached)
    alpha_score = Column(Float, nullable=True)
    best_category = Column(String(50), nullable=True)
    
    # Relationships
    positions = relationship("PositionSnapshot", back_populates="trader", cascade="all, delete-orphan")
    trades = relationship("Trade", back_populates="trader", cascade="all, delete-orphan")
    metrics = relationship("TraderMetrics", back_populates="trader", cascade="all, delete-orphan")
    
    def __repr__(self):
        return f"<Trader {self.wallet_address[:10]}... username={self.username}>"

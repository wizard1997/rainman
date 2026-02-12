"""Main tracking service that fetches and stores Polymarket data."""
import logging
import asyncio
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional

from sqlalchemy.orm import Session
from sqlalchemy import func

from src.ingestion.polymarket_client import PolymarketClient
from src.db.database import SessionLocal
from src.models import Trader, PositionSnapshot, Trade, TradeSide, TradeStatus, TraderMetrics

logger = logging.getLogger(__name__)


class TraderTracker:
    """Service to track Polymarket traders and their positions."""
    
    def __init__(self):
        self.client = PolymarketClient()
        self.db = SessionLocal()
    
    async def close(self):
        """Clean up resources."""
        await self.client.close()
        self.db.close()
    
    # ==================== Trader Discovery ====================
    
    async def discover_top_traders(
        self,
        limit: int = 500,
        time_periods: List[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Discover top traders from leaderboard.
        
        Fetches from multiple time periods and categories to get comprehensive list.
        """
        if time_periods is None:
            time_periods = ["DAY", "WEEK", "MONTH", "ALL"]
        
        all_traders = {}
        
        for period in time_periods:
            try:
                traders = await self.client.get_leaderboard(
                    category="OVERALL",
                    time_period=period,
                    order_by="PNL",
                    limit=50
                )
                
                for trader in traders:
                    addr = trader.get("proxyWallet") or trader.get("address")
                    if addr and addr not in all_traders:
                        all_traders[addr] = {
                            "wallet_address": addr,
                            "username": trader.get("userName"),
                            "profile_image": trader.get("profileImage"),
                            "twitter": trader.get("xUsername"),
                            "is_verified": trader.get("verifiedBadge", False),
                            "pnl": trader.get("pnl", 0),
                            "volume": trader.get("vol", 0),
                        }
                
                logger.info(f"Discovered {len(traders)} traders from {period} leaderboard")
                
                # Rate limiting - be nice to the API
                await asyncio.sleep(0.5)
                
            except Exception as e:
                logger.error(f"Failed to fetch {period} leaderboard: {e}")
        
        # Also get top volume traders
        try:
            volume_leaders = await self.client.get_leaderboard(
                category="OVERALL",
                time_period="MONTH",
                order_by="VOL",
                limit=50
            )
            
            for trader in volume_leaders:
                addr = trader.get("proxyWallet") or trader.get("address")
                if addr and addr not in all_traders:
                    all_traders[addr] = {
                        "wallet_address": addr,
                        "username": trader.get("userName"),
                        "profile_image": trader.get("profileImage"),
                        "twitter": trader.get("xUsername"),
                        "is_verified": trader.get("verifiedBadge", False),
                        "pnl": trader.get("pnl", 0),
                        "volume": trader.get("vol", 0),
                    }
        except Exception as e:
            logger.error(f"Failed to fetch volume leaderboard: {e}")
        
        trader_list = list(all_traders.values())
        logger.info(f"Total unique traders discovered: {len(trader_list)}")
        return trader_list[:limit]
    
    async def sync_traders_to_db(self, traders: List[Dict[str, Any]]) -> int:
        """
        Save discovered traders to database.
        
        Returns number of new traders added.
        """
        new_count = 0
        
        for trader_data in traders:
            existing = self.db.query(Trader).filter(
                Trader.wallet_address == trader_data["wallet_address"]
            ).first()
            
            if not existing:
                trader = Trader(
                    wallet_address=trader_data["wallet_address"],
                    username=trader_data.get("username"),
                    profile_image_url=trader_data.get("profile_image"),
                    twitter_username=trader_data.get("twitter"),
                    is_verified=trader_data.get("is_verified", False),
                    track_reason="leaderboard"
                )
                self.db.add(trader)
                new_count += 1
                logger.debug(f"Added new trader: {trader_data['wallet_address'][:10]}...")
            else:
                # Update last seen
                existing.last_seen_at = datetime.utcnow()
        
        self.db.commit()
        logger.info(f"Added {new_count} new traders, updated existing")
        return new_count
    
    # ==================== Position Tracking ====================
    
    async def snapshot_trader_positions(self, wallet_address: str) -> int:
        """
        Take a snapshot of a trader's current positions.
        
        Returns number of positions saved.
        """
        try:
            positions = await self.client.get_user_positions(wallet_address)
            
            if not positions:
                logger.debug(f"No positions for {wallet_address[:10]}...")
                return 0
            
            snapshot_count = 0
            
            for pos in positions:
                snapshot = PositionSnapshot(
                    trader_id=wallet_address,
                    market_id=pos.get("conditionId", ""),
                    asset_id=pos.get("asset", ""),
                    outcome=pos.get("outcome", "Unknown"),
                    size=float(pos.get("size", 0)),
                    avg_price=float(pos.get("avgPrice", 0)) / 100 if pos.get("avgPrice") else 0,  # Convert from cents
                    initial_value=float(pos.get("initialValue", 0)),
                    current_value=float(pos.get("currentValue", 0)),
                    realized_pnl=float(pos.get("realizedPnl", 0)),
                    unrealized_pnl=float(pos.get("cashPnl", 0)),  # cashPnl seems to be unrealized
                    total_pnl=float(pos.get("realizedPnl", 0)) + float(pos.get("cashPnl", 0)),
                    percent_pnl=float(pos.get("percentPnl", 0)),
                    cur_price=float(pos.get("curPrice", 0)) / 100 if pos.get("curPrice") else None,
                    market_title=pos.get("title"),
                    event_slug=pos.get("eventSlug"),
                    end_date=datetime.fromisoformat(pos.get("endDate").replace('Z', '+00:00')) if pos.get("endDate") else None,
                    is_closed=0 if pos.get("redeemable") == False else 1
                )
                
                self.db.add(snapshot)
                snapshot_count += 1
            
            self.db.commit()
            logger.debug(f"Saved {snapshot_count} positions for {wallet_address[:10]}...")
            return snapshot_count
            
        except Exception as e:
            logger.error(f"Failed to snapshot positions for {wallet_address}: {e}")
            self.db.rollback()
            return 0
    
    async def snapshot_all_traders(self, batch_size: int = 10) -> Dict[str, int]:
        """
        Snapshot positions for all tracked traders.
        
        Process in batches to avoid overwhelming the API.
        """
        traders = self.db.query(Trader).filter(Trader.is_tracked == True).all()
        
        results = {
            "total_traders": len(traders),
            "successful": 0,
            "failed": 0,
            "total_positions": 0
        }
        
        for i in range(0, len(traders), batch_size):
            batch = traders[i:i + batch_size]
            
            tasks = [
                self.snapshot_trader_positions(t.wallet_address)
                for t in batch
            ]
            
            batch_results = await asyncio.gather(*tasks, return_exceptions=True)
            
            for trader, result in zip(batch, batch_results):
                if isinstance(result, Exception):
                    logger.warning(f"Failed to snapshot {trader.wallet_address[:10]}...: {result}")
                    results["failed"] += 1
                else:
                    results["successful"] += 1
                    results["total_positions"] += result
            
            # Rate limiting
            await asyncio.sleep(1)
            
            logger.info(f"Processed batch {i//batch_size + 1}/{(len(traders) + batch_size - 1)//batch_size}")
        
        logger.info(f"Snapshot complete: {results}")
        return results
    
    # ==================== Main Loop ====================
    
    async def run_discovery(self):
        """One-time discovery of top traders."""
        logger.info("Starting trader discovery...")
        traders = await self.discover_top_traders(limit=500)
        new_count = await self.sync_traders_to_db(traders)
        logger.info(f"Discovery complete. Added {new_count} new traders.")
    
    async def run_snapshot_cycle(self):
        """Single snapshot cycle of all trader positions."""
        logger.info("Starting position snapshot cycle...")
        results = await self.snapshot_all_traders(batch_size=5)
        logger.info(f"Snapshot cycle complete: {results}")
    
    async def run_continuous(self, interval_seconds: int = 60):
        """
        Run continuous tracking loop.
        
        This is the main production loop.
        """
        logger.info(f"Starting continuous tracking (interval: {interval_seconds}s)")
        
        # Initial discovery
        await self.run_discovery()
        
        while True:
            try:
                await self.run_snapshot_cycle()
                logger.info(f"Sleeping for {interval_seconds} seconds...")
                await asyncio.sleep(interval_seconds)
            except Exception as e:
                logger.error(f"Error in continuous loop: {e}")
                await asyncio.sleep(10)  # Short sleep on error

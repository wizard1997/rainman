"""Polymarket API client."""
import logging
from typing import Optional, List, Dict, Any
from datetime import datetime

import httpx

from src.config import settings

logger = logging.getLogger(__name__)


class PolymarketClient:
    """Client for Polymarket Data API."""
    
    def __init__(self):
        self.data_api_url = settings.polymarket_data_api_url
        self.gamma_api_url = settings.polymarket_gamma_api_url
        self.clob_api_url = settings.polymarket_clob_api_url
        
        # Create async client for concurrent requests
        self.client = httpx.AsyncClient(
            timeout=30.0,
            limits=httpx.Limits(max_connections=50, max_keepalive_connections=20)
        )
    
    async def close(self):
        """Close HTTP client."""
        await self.client.aclose()
    
    # ==================== Leaderboard Endpoints ====================
    
    async def get_leaderboard(
        self,
        category: str = "OVERALL",
        time_period: str = "MONTH",
        order_by: str = "PNL",
        limit: int = 50,
        offset: int = 0
    ) -> List[Dict[str, Any]]:
        """
        Get trader leaderboard rankings.
        
        Args:
            category: OVERALL, POLITICS, SPORTS, CRYPTO, CULTURE, etc.
            time_period: DAY, WEEK, MONTH, ALL
            order_by: PNL (profit/loss) or VOL (volume)
            limit: 1-50
            offset: For pagination
        """
        url = f"{self.data_api_url}/v1/leaderboard"
        params = {
            "category": category,
            "timePeriod": time_period,
            "orderBy": order_by,
            "limit": limit,
            "offset": offset
        }
        
        try:
            response = await self.client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
            logger.info(f"Fetched leaderboard: {len(data)} traders")
            return data
        except httpx.HTTPError as e:
            logger.error(f"Failed to fetch leaderboard: {e}")
            raise
    
    # ==================== User Data Endpoints ====================
    
    async def get_user_positions(
        self,
        wallet_address: str
    ) -> List[Dict[str, Any]]:
        """
        Get current positions for a user.
        
        Returns positions with P&L already calculated by Polymarket.
        """
        url = f"{self.data_api_url}/v1/positions"
        params = {"user": wallet_address}
        
        try:
            response = await self.client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
            logger.debug(f"Fetched {len(data)} positions for {wallet_address[:10]}...")
            return data
        except httpx.HTTPError as e:
            logger.error(f"Failed to fetch positions for {wallet_address}: {e}")
            raise
    
    async def get_user_trades(
        self,
        wallet_address: str,
        limit: int = 100
    ) -> List[Dict[str, Any]]:
        """
        Get trade history for a user.
        
        Note: These are the raw trades from the CLOB, not reconstructed.
        """
        url = f"{self.data_api_url}/v1/trades"
        params = {
            "user": wallet_address,
            "limit": limit
        }
        
        try:
            response = await self.client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
            logger.debug(f"Fetched {len(data)} trades for {wallet_address[:10]}...")
            return data
        except httpx.HTTPError as e:
            logger.error(f"Failed to fetch trades for {wallet_address}: {e}")
            raise
    
    async def get_user_activity(
        self,
        wallet_address: str,
        limit: int = 100
    ) -> List[Dict[str, Any]]:
        """Get user activity (deposits, withdrawals, trades, etc.)."""
        url = f"{self.data_api_url}/v1/activity"
        params = {
            "user": wallet_address,
            "limit": limit
        }
        
        try:
            response = await self.client.get(url, params=params)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as e:
            logger.error(f"Failed to fetch activity for {wallet_address}: {e}")
            raise
    
    # ==================== Market Data Endpoints ====================
    
    async def get_markets(
        self,
        limit: int = 100,
        offset: int = 0,
        active: bool = True
    ) -> List[Dict[str, Any]]:
        """Get markets from Gamma API."""
        url = f"{self.gamma_api_url}/markets"
        params = {
            "limit": limit,
            "offset": offset,
            "active": active
        }
        
        try:
            response = await self.client.get(url, params=params)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as e:
            logger.error(f"Failed to fetch markets: {e}")
            raise
    
    async def get_events(
        self,
        limit: int = 100,
        offset: int = 0
    ) -> List[Dict[str, Any]]:
        """Get events from Gamma API."""
        url = f"{self.gamma_api_url}/events"
        params = {
            "limit": limit,
            "offset": offset
        }
        
        try:
            response = await self.client.get(url, params=params)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as e:
            logger.error(f"Failed to fetch events: {e}")
            raise
    
    # ==================== Batch Operations ====================
    
    async def get_multiple_users_positions(
        self,
        wallet_addresses: List[str]
    ) -> Dict[str, List[Dict[str, Any]]]:
        """
        Fetch positions for multiple users concurrently.
        
        This is the main workhorse for tracking top traders.
        """
        tasks = [
            self.get_user_positions(addr)
            for addr in wallet_addresses
        ]
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        output = {}
        for addr, result in zip(wallet_addresses, results):
            if isinstance(result, Exception):
                logger.warning(f"Failed to fetch positions for {addr[:10]}...: {result}")
                output[addr] = []
            else:
                output[addr] = result
        
        return output


# Import asyncio here to avoid circular import issues
import asyncio

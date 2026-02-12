"""Polymarket connector for Clawdbot."""
import logging
from typing import Optional, Dict, Any
import httpx

from src.config import settings

logger = logging.getLogger(__name__)


class PolymarketConnector:
    """
    Connector for Polymarket API.
    
    Provides price data and (optionally) trade execution.
    """
    
    def __init__(self):
        self.data_api = settings.polymarket_data_api_url
        self.clob_api = settings.polymarket_clob_api_url
        self.client = httpx.AsyncClient(timeout=10.0)
    
    async def get_price(self, condition_id: str) -> Optional[float]:
        """
        Get current price for a market.
        
        Returns midprice (average of bid/ask) or last trade price.
        """
        try:
            # Get market data from Gamma API
            url = f"{settings.polymarket_gamma_api_url}/markets"
            params = {"conditionIds": condition_id}
            
            response = await self.client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
            
            if not data:
                return None
            
            market = data[0]
            
            # Get YES token price
            # Polymarket returns prices in cents (0-100)
            yes_price = market.get("outcomePrices", [0, 0])[0]
            if isinstance(yes_price, str):
                yes_price = float(yes_price)
            
            return yes_price
            
        except Exception as e:
            logger.error(f"Error fetching Polymarket price for {condition_id}: {e}")
            return None
    
    async def get_orderbook(self, token_id: str) -> Optional[Dict]:
        """Get orderbook for a specific token."""
        try:
            url = f"{self.clob_api}/book"
            params = {"token_id": token_id}
            
            response = await self.client.get(url, params=params)
            response.raise_for_status()
            return response.json()
            
        except Exception as e:
            logger.error(f"Error fetching orderbook: {e}")
            return None
    
    async def get_midprice(self, token_id: str) -> Optional[float]:
        """Get midprice from orderbook."""
        try:
            url = f"{self.clob_api}/midpoint"
            params = {"token_id": token_id}
            
            response = await self.client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
            return data.get("mid")
            
        except Exception as e:
            logger.error(f"Error fetching midprice: {e}")
            return None
    
    async def close(self):
        """Close HTTP client."""
        await self.client.aclose()

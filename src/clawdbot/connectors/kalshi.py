"""Kalshi connector for Clawdbot with API key authentication."""
import logging
import os
from typing import Optional, Dict, Any, List
from datetime import datetime

import httpx

logger = logging.getLogger(__name__)


class KalshiConnector:
    """
    Connector for Kalshi API with authentication.
    
    Supports both read-only (market data) and trading operations.
    Safety flag KALSHI_READ_ONLY prevents accidental trades.
    """
    
    DEMO_API_URL = "https://demo.api.kalshi.com/trade-api/v2"
    PROD_API_URL = "https://trading-api.kalshi.com/v1"
    
    def __init__(self, 
                 api_key: Optional[str] = None,
                 private_key_path: Optional[str] = None,
                 use_demo: bool = False,
                 read_only: bool = True):
        """
        Initialize Kalshi connector.
        
        Args:
            api_key: Kalshi API key (or from KALSHI_API_KEY env var)
            private_key_path: Path to private key file for signing
            use_demo: Use demo/sandbox environment
            read_only: If True, prevents any trading operations
        """
        self.api_key = api_key or os.getenv("KALSHI_API_KEY")
        self.private_key_path = private_key_path or os.getenv("KALSHI_PRIVATE_KEY_PATH")
        self.use_demo = use_demo if not os.getenv("KALSHI_USE_DEMO") else os.getenv("KALSHI_USE_DEMO").lower() == "true"
        self.read_only = read_only if not os.getenv("KALSHI_READ_ONLY") else os.getenv("KALSHI_READ_ONLY").lower() == "true"
        
        self.base_url = self.DEMO_API_URL if self.use_demo else self.PROD_API_URL
        self.client = httpx.AsyncClient(timeout=30.0)
        
        self.authenticated = False
        self._last_auth_time = None
        
        if self.read_only:
            logger.info("🛡️ Kalshi connector in READ-ONLY mode (trades blocked)")
        
        if self.api_key:
            logger.info("✅ Kalshi API key configured")
        else:
            logger.warning("⚠️ No Kalshi API key found - set KALSHI_API_KEY env var")
    
    def _get_headers(self) -> Dict[str, str]:
        """Get authentication headers."""
        headers = {
            "Content-Type": "application/json"
        }
        
        if self.api_key:
            # Kalshi uses Bearer token auth
            headers["Authorization"] = f"Bearer {self.api_key}"
        
        return headers
    
    async def authenticate(self) -> bool:
        """
        Test authentication by fetching account info.
        Returns True if successful.
        """
        if not self.api_key:
            logger.error("Cannot authenticate: No API key provided")
            return False
        
        try:
            # Try to fetch account balance as auth test
            url = f"{self.base_url}/portfolio/balance"
            response = await self.client.get(url, headers=self._get_headers())
            
            if response.status_code == 200:
                self.authenticated = True
                self._last_auth_time = datetime.utcnow()
                data = response.json()
                balance = data.get("balance", 0)
                logger.info(f"✅ Kalshi authentication successful")
                logger.info(f"   Environment: {'DEMO' if self.use_demo else 'PRODUCTION'}")
                logger.info(f"   Balance: ${balance:,.2f}")
                return True
            else:
                logger.error(f"❌ Kalshi auth failed: {response.status_code} - {response.text}")
                return False
                
        except Exception as e:
            logger.error(f"❌ Kalshi authentication error: {e}")
            return False
    
    async def get_price(self, ticker: str) -> Optional[float]:
        """
        Get current price for a market.
        
        Returns price as probability (0.0 to 1.0).
        """
        try:
            url = f"{self.base_url}/markets/{ticker}"
            
            response = await self.client.get(url, headers=self._get_headers())
            
            if response.status_code != 200:
                logger.warning(f"Kalshi price fetch failed for {ticker}: {response.status_code}")
                return None
            
            data = response.json()
            market = data.get("market", {})
            
            # Kalshi returns price in cents (0-100)
            # Use midprice (average of bid/ask) or last price
            yes_bid = market.get("yes_bid", 0)
            yes_ask = market.get("yes_ask", 0)
            
            if yes_bid and yes_ask:
                midprice = (yes_bid + yes_ask) / 2 / 100.0
                return midprice
            elif yes_bid:
                return yes_bid / 100.0
            else:
                return None
                
        except Exception as e:
            logger.error(f"Error fetching Kalshi price for {ticker}: {e}")
            return None
    
    async def get_markets(self, 
                         status: str = "open", 
                         limit: int = 100,
                         category: Optional[str] = None) -> List[Dict]:
        """
        Get list of markets.
        
        Args:
            status: "open", "closed", or "settled"
            limit: Max markets to return
            category: Filter by category (optional)
        """
        try:
            url = f"{self.base_url}/markets"
            params = {"status": status, "limit": limit}
            
            if category:
                params["category"] = category
            
            response = await self.client.get(url, params=params, headers=self._get_headers())
            response.raise_for_status()
            data = response.json()
            
            markets = data.get("markets", [])
            logger.debug(f"Fetched {len(markets)} Kalshi markets")
            return markets
            
        except Exception as e:
            logger.error(f"Error fetching Kalshi markets: {e}")
            return []
    
    async def get_market_orderbook(self, ticker: str) -> Optional[Dict]:
        """
        Get orderbook for a specific market.
        
        Returns bids and asks with sizes.
        """
        try:
            url = f"{self.base_url}/markets/{ticker}/orderbook"
            
            response = await self.client.get(url, headers=self._get_headers())
            response.raise_for_status()
            
            return response.json()
            
        except Exception as e:
            logger.error(f"Error fetching Kalshi orderbook for {ticker}: {e}")
            return None
    
    async def get_portfolio(self) -> Optional[Dict]:
        """
        Get account portfolio information.
        
        Requires authentication.
        """
        if not self.api_key:
            logger.error("Cannot fetch portfolio: No API key")
            return None
        
        try:
            url = f"{self.base_url}/portfolio"
            
            response = await self.client.get(url, headers=self._get_headers())
            response.raise_for_status()
            
            return response.json()
            
        except Exception as e:
            logger.error(f"Error fetching Kalshi portfolio: {e}")
            return None
    
    async def get_positions(self) -> List[Dict]:
        """
        Get current positions.
        
        Requires authentication.
        """
        if not self.api_key:
            logger.error("Cannot fetch positions: No API key")
            return []
        
        try:
            url = f"{self.base_url}/portfolio/positions"
            
            response = await self.client.get(url, headers=self._get_headers())
            response.raise_for_status()
            
            data = response.json()
            positions = data.get("positions", [])
            return positions
            
        except Exception as e:
            logger.error(f"Error fetching Kalshi positions: {e}")
            return []
    
    # ==================== TRADING OPERATIONS ====================
    # These require read_only=False
    
    async def place_order(self, 
                         ticker: str,
                         side: str,
                         price: float,
                         count: int) -> Optional[Dict]:
        """
        Place an order. BLOCKED if read_only=True.
        
        Args:
            ticker: Market ticker
            side: "yes" or "no"
            price: Price in cents (0-100)
            count: Number of contracts
        """
        if self.read_only:
            logger.error("🚫 TRADING BLOCKED: read_only mode is enabled")
            logger.error(f"   Would have placed: {side.upper()} {count} @ {price}c on {ticker}")
            return None
        
        if not self.api_key:
            logger.error("Cannot place order: No API key")
            return None
        
        try:
            url = f"{self.base_url}/portfolio/orders"
            
            payload = {
                "ticker": ticker,
                "side": side,
                "price": int(price),
                "count": count
            }
            
            logger.info(f"📊 PLACING ORDER: {side.upper()} {count} @ {price}c on {ticker}")
            
            response = await self.client.post(
                url, 
                json=payload,
                headers=self._get_headers()
            )
            response.raise_for_status()
            
            data = response.json()
            logger.info(f"✅ Order placed: {data.get('order_id')}")
            return data
            
        except Exception as e:
            logger.error(f"Error placing Kalshi order: {e}")
            return None
    
    async def cancel_order(self, order_id: str) -> bool:
        """Cancel an open order. BLOCKED if read_only=True."""
        if self.read_only:
            logger.error("🚫 CANCEL BLOCKED: read_only mode is enabled")
            return False
        
        try:
            url = f"{self.base_url}/portfolio/orders/{order_id}"
            
            response = await self.client.delete(url, headers=self._get_headers())
            response.raise_for_status()
            
            logger.info(f"✅ Order cancelled: {order_id}")
            return True
            
        except Exception as e:
            logger.error(f"Error cancelling order: {e}")
            return False
    
    async def close(self):
        """Close HTTP client."""
        await self.client.aclose()

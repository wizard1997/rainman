"""Polymarket WebSocket client for real-time trade detection."""
import asyncio
import json
import logging
from typing import Callable, Optional
from datetime import datetime

import websockets
from websockets.exceptions import ConnectionClosed

from src.config import settings

logger = logging.getLogger(__name__)


class PolymarketWebSocket:
    """
    WebSocket client for real-time Polymarket data.
    
    Connects to the CLOB WebSocket for order book updates.
    """
    
    CLOB_WS_URL = "wss://ws-subscriptions-clob.polymarket.com/ws/"
    
    def __init__(self):
        self.ws: Optional[websockets.WebSocketClientProtocol] = None
        self.is_connected = False
        self.reconnect_delay = 5
        self.max_reconnect_delay = 60
        self.subscriptions = set()
        self.message_handlers: List[Callable] = []
        
    async def connect(self):
        """Connect to WebSocket."""
        while True:
            try:
                logger.info(f"Connecting to Polymarket WebSocket: {self.CLOB_WS_URL}")
                self.ws = await websockets.connect(self.CLOB_WS_URL)
                self.is_connected = True
                self.reconnect_delay = 5  # Reset on successful connection
                logger.info("WebSocket connected successfully")
                
                # Resubscribe to previous channels
                for channel in self.subscriptions:
                    await self.subscribe(channel)
                
                return
                
            except Exception as e:
                logger.error(f"WebSocket connection failed: {e}")
                logger.info(f"Retrying in {self.reconnect_delay} seconds...")
                await asyncio.sleep(self.reconnect_delay)
                self.reconnect_delay = min(self.reconnect_delay * 2, self.max_reconnect_delay)
    
    async def disconnect(self):
        """Disconnect from WebSocket."""
        if self.ws:
            self.is_connected = False
            await self.ws.close()
            logger.info("WebSocket disconnected")
    
    async def subscribe(self, channel: str):
        """Subscribe to a channel."""
        self.subscriptions.add(channel)
        
        if self.is_connected and self.ws:
            message = {
                "type": "subscribe",
                "channel": channel
            }
            await self.ws.send(json.dumps(message))
            logger.info(f"Subscribed to: {channel}")
    
    async def unsubscribe(self, channel: str):
        """Unsubscribe from a channel."""
        self.subscriptions.discard(channel)
        
        if self.is_connected and self.ws:
            message = {
                "type": "unsubscribe",
                "channel": channel
            }
            await self.ws.send(json.dumps(message))
            logger.info(f"Unsubscribed from: {channel}")
    
    def add_handler(self, handler: Callable):
        """Add a message handler."""
        self.message_handlers.append(handler)
    
    async def listen(self):
        """Main listen loop."""
        while True:
            try:
                if not self.is_connected:
                    await self.connect()
                
                message = await self.ws.recv()
                data = json.loads(message)
                
                # Process message through all handlers
                for handler in self.message_handlers:
                    try:
                        await handler(data)
                    except Exception as e:
                        logger.error(f"Handler error: {e}")
                        
            except ConnectionClosed:
                logger.warning("WebSocket connection closed, reconnecting...")
                self.is_connected = False
                await asyncio.sleep(self.reconnect_delay)
                self.reconnect_delay = min(self.reconnect_delay * 2, self.max_reconnect_delay)
                
            except Exception as e:
                logger.error(f"WebSocket error: {e}")
                await asyncio.sleep(1)


class TradeAlertManager:
    """
    Manager for trade alerts on top traders.
    
    Monitors WebSocket for trades from tracked wallets and sends alerts.
    """
    
    def __init__(self, db_session_factory):
        self.ws_client = PolymarketWebSocket()
        self.db_session_factory = db_session_factory
        self.tracked_wallets = set()
        self.alert_handlers = []
        
        # Add our handler
        self.ws_client.add_handler(self._handle_message)
        
    def add_alert_handler(self, handler: Callable):
        """Add an alert handler (e.g., Discord, email, webhook)."""
        self.alert_handlers.append(handler)
    
    async def load_tracked_wallets(self):
        """Load top traders to track from database."""
        from sqlalchemy.orm import Session
        from src.models import Trader
        
        db = self.db_session_factory()
        try:
            # Get top 50 traders by alpha score
            traders = db.query(Trader).filter(
                Trader.is_tracked == True,
                Trader.alpha_score.isnot(None)
            ).order_by(Trader.alpha_score.desc()).limit(50).all()
            
            self.tracked_wallets = {t.wallet_address.lower() for t in traders}
            logger.info(f"Tracking {len(self.tracked_wallets)} top wallets")
            
        finally:
            db.close()
    
    async def _handle_message(self, data: dict):
        """Handle incoming WebSocket messages."""
        # CLOB WebSocket sends various message types
        msg_type = data.get("type")
        
        if msg_type == "trade":
            await self._process_trade(data)
        elif msg_type == "order":
            await self._process_order(data)
    
    async def _process_trade(self, data: dict):
        """Process a trade message."""
        # Extract trade details
        maker = data.get("maker", "").lower()
        taker = data.get("taker", "").lower()
        
        # Check if either party is a tracked wallet
        tracked_party = None
        side = None
        
        if maker in self.tracked_wallets:
            tracked_party = maker
            side = "SELL"  # Maker is selling
        elif taker in self.tracked_wallets:
            tracked_party = taker
            side = "BUY"   # Taker is buying
        
        if tracked_party:
            alert = {
                "type": "trade",
                "timestamp": datetime.utcnow().isoformat(),
                "wallet": tracked_party,
                "side": side,
                "market": data.get("market", "Unknown"),
                "asset_id": data.get("asset_id"),
                "size": float(data.get("size", 0)),
                "price": float(data.get("price", 0)),
                "transaction_hash": data.get("transaction_hash")
            }
            
            await self._send_alert(alert)
    
    async def _process_order(self, data: dict):
        """Process an order message (for faster detection)."""
        # Orders appear before trades, giving us even earlier detection
        owner = data.get("owner", "").lower()
        
        if owner in self.tracked_wallets:
            alert = {
                "type": "order",
                "timestamp": datetime.utcnow().isoformat(),
                "wallet": owner,
                "side": data.get("side"),
                "market": data.get("market", "Unknown"),
                "size": float(data.get("size", 0)),
                "price": float(data.get("price", 0)),
                "order_id": data.get("order_id")
            }
            
            await self._send_alert(alert)
    
    async def _send_alert(self, alert: dict):
        """Send alert through all handlers."""
        logger.info(f"🚨 ALERT: {alert['wallet'][:12]}... {alert.get('side', 'TRADE')} {alert.get('size', 0)} @ {alert.get('price', 0)}")
        
        for handler in self.alert_handlers:
            try:
                await handler(alert)
            except Exception as e:
                logger.error(f"Alert handler error: {e}")
    
    async def run(self):
        """Main run loop."""
        await self.load_tracked_wallets()
        
        # Subscribe to market channel for all trades
        await self.ws_client.subscribe("market")
        
        # Start listening
        await self.ws_client.listen()


# Example alert handlers
async def console_alert_handler(alert: dict):
    """Print alert to console."""
    print(f"\n{'='*60}")
    print(f"🚨 TRADE ALERT - {alert['timestamp']}")
    print(f"{'='*60}")
    print(f"Wallet: {alert['wallet']}")
    print(f"Action: {alert.get('side', 'TRADE')}")
    print(f"Market: {alert['market']}")
    print(f"Size: {alert.get('size', 'Unknown')}")
    print(f"Price: {alert.get('price', 'Unknown')}")
    if alert.get('transaction_hash'):
        print(f"Tx: {alert['transaction_hash']}")
    print(f"{'='*60}\n")


async def discord_alert_handler(alert: dict, webhook_url: str = None):
    """Send alert to Discord webhook."""
    if not webhook_url:
        return
    
    import httpx
    
    embed = {
        "title": f"🚨 {alert.get('side', 'TRADE')} Alert",
        "color": 3447003 if alert.get('side') == "BUY" else 15158332,
        "fields": [
            {"name": "Wallet", "value": f"`{alert['wallet'][:20]}...`", "inline": True},
            {"name": "Action", "value": alert.get('side', 'TRADE'), "inline": True},
            {"name": "Market", "value": alert.get('market', 'Unknown')[:100], "inline": False},
            {"name": "Size", "value": str(alert.get('size', 'Unknown')), "inline": True},
            {"name": "Price", "value": str(alert.get('price', 'Unknown')), "inline": True}
        ],
        "timestamp": alert['timestamp']
    }
    
    payload = {"embeds": [embed]}
    
    async with httpx.AsyncClient() as client:
        try:
            await client.post(webhook_url, json=payload)
        except Exception as e:
            logger.error(f"Discord webhook error: {e}")

# 🤖 Clawdbot SDK

A modular, extensible trading bot framework for prediction markets.

Inspired by [Clawdbot](https://github.com/clawdbot) - bringing automated alpha hunting to Polymarket & Kalshi.

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                      CLAWDBOT CORE                               │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐          │
│  │   Signal     │  │   Strategy   │  │  Execution   │          │
│  │   Detectors  │→ │   Engine     │→ │   Engine     │          │
│  └──────────────┘  └──────────────┘  └──────────────┘          │
└─────────────────────────────────────────────────────────────────┘
         ↓                     ↓                     ↓
┌─────────────────────────────────────────────────────────────────┐
│                    PLUGINS & STRATEGIES                          │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐          │
│  │  Divergence  │  │ Smart Money  │  │   Custom     │          │
│  │     Arb      │  │   Follower   │  │  Strategies  │          │
│  └──────────────┘  └──────────────┘  └──────────────┘          │
└─────────────────────────────────────────────────────────────────┘
         ↓                     ↓                     ↓
┌─────────────────────────────────────────────────────────────────┐
│                    PLATFORM CONNECTORS                           │
│       Polymarket              Kalshi              (More...)      │
└─────────────────────────────────────────────────────────────────┘
```

## Quick Start

### 1. Start with Paper Trading ($10)

```bash
cd ~/workspace/polymarket-tracker
source venv/bin/activate

# Run Clawdbot with $10 paper trading
python tracker.py clawdbot \
  --paper \
  --capital 100 \
  --max-position 10
```

### 2. Map Markets First

```bash
# Find overlapping markets between Polymarket and Kalshi
python scripts/map_markets.py find-matches

# Save verified pairs to database
python scripts/map_markets.py find-matches --save

# View saved pairs
python scripts/map_markets.py list-pairs
```

### 3. Run Divergence Scanner

```bash
# Scan for price divergences
python tracker.py divergence-scanner
```

## Configuration

Create a config file in `clawdbot_configs/`:

```json
{
  "name": "My Divergence Bot",
  "initial_capital": 100,
  "max_position_size": 10,
  "max_positions": 5,
  "paper_trading": true,
  "min_confidence": 0.65,
  "min_signal_strength": "MEDIUM",
  "strategies": ["divergence_arb"],
  "platforms": ["polymarket", "kalshi"]
}
```

## Strategies

### 1. Divergence Arbitrage (Built-in)

Detects price differences between Polymarket and Kalshi for the same market.

**How it works:**
1. Scan both platforms every 30 seconds
2. Calculate price divergence
3. Signal when divergence > 5%
4. Trade on the lagging platform
5. Profit when prices converge

**Config:**
```bash
python tracker.py clawdbot --paper
```

### 2. Smart Money Follower (Built-in)

Follows top-performing Polymarket traders.

**How it works:**
1. Track wallets with high alpha scores
2. Detect large position changes
3. Copy their trades with delay
4. Size based on their conviction

**Config:**
```python
strategy = SmartMoneyFollowerStrategy(config)
strategy.load_top_traders(db, limit=20)
```

### 3. Build Your Own Strategy

```python
from src.clawdbot.core import Strategy, SignalDetector, Signal

class MyStrategy(Strategy):
    def __init__(self, config):
        super().__init__("MyStrategy", config)
        
        # Add custom detector
        self.add_detector(MySignalDetector())
        
        # Set executor
        self.set_executor(PaperExecutor(config))

class MySignalDetector(SignalDetector):
    async def detect(self) -> List[Signal]:
        # Your detection logic
        signals = []
        # ... detect opportunities ...
        return signals
```

## Signal Types

| Type | Description |
|------|-------------|
| `PRICE_DIVERGENCE` | Cross-platform price differences |
| `MOMENTUM` | Rapid price movement |
| `SMART_MONEY` | Top trader activity |
| `WHALE_MOVE` | Large position changes |
| `ARBITRAGE` | Risk-free profit opportunity |
| `NEWS_DRIVEN` | Event-based signals |
| `CUSTOM` | Your own signals |

## Execution Engines

### Paper Executor
Simulates trades, tracks P&L, no real money risk.

```python
executor = PaperExecutor(config)
```

### Alert Executor
Sends notifications only, no trading.

```python
executor = AlertExecutor(config)
executor.add_handler(discord_webhook)
```

### Live Executor (Coming Soon)
Execute real trades via API.

## CLI Commands

| Command | Description |
|---------|-------------|
| `clawdbot` | Run the trading bot |
| `divergence-scanner` | Scan for price divergences |
| `whale-watch` | Monitor specific wallets |
| `server` | Web dashboard |
| `alerts` | Real-time trade alerts |

## Risk Management

Built-in safeguards:

- **Max position size**: Limit exposure per trade
- **Max daily loss**: Stop trading after loss threshold
- **Max drawdown**: Portfolio-level protection
- **Cooldown periods**: Pause after losses
- **Correlation checks**: Verify markets are related

## Extending Clawdbot

### Add New Connector

```python
class NewExchangeConnector:
    async def get_price(self, market_id: str) -> float:
        # Fetch price from new exchange
        pass
```

### Add New Signal Detector

```python
class NewsDetector(SignalDetector):
    async def detect(self) -> List[Signal]:
        # Scrape news, social media, etc.
        # Generate signals based on sentiment
        pass
```

### Add Alert Handler

```python
async def discord_handler(alert):
    # Send to Discord webhook
    pass

bot.add_alert_handler(discord_handler)
```

## Monitoring

### Web Dashboard
```bash
python tracker.py server
# Open http://localhost:8000
```

### Console Output
```
🤖 CLAWDBOT STARTING
Name: PM-Kalshi Divergence Bot
Mode: PAPER
Capital: $100
Max Position: $10

🚨 ALERT: Fed Rate Decision
   Confidence: 85%
   Price: $0.65
   Suggested Action: BUY_KALSHI

📊 PAPER TRADE: Fed Rate Decision | Size: $10.00 | Cash: $90.00
📊 PAPER CLOSE: Position abc123 | P&L: +$1.20 (+12%) | Reason: target_hit
```

## From Clawdbot → This SDK

| Clawdbot | Our SDK |
|----------|---------|
| `entry_threshold: <0.15¢` | `min_confidence: 0.65` |
| `exit_threshold: >0.45¢` | `exit_threshold: target_price` |
| `max_position: $5.00` | `max_position_size: 10.0` |
| `scan run: every 2 mins` | `interval_seconds: 30` |
| `safeguards: Enabled` | `safeguards.enabled: true` |
| `trend detection` | Signal confidence scoring |

## Roadmap

- [x] Core SDK architecture
- [x] Divergence arbitrage strategy
- [x] Paper trading executor
- [x] Alert system
- [ ] Live trading execution
- [ ] More platform connectors
- [ ] ML-based signal detection
- [ ] Portfolio optimization
- [ ] Backtesting framework

## License

Private - Not for distribution

---

Built with ❤️ for the prediction market community.

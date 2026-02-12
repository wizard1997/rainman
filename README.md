# Polymarket Trader Tracker + Clawdbot SDK

A complete platform for tracking, analyzing, and trading prediction markets on Polymarket and Kalshi. Includes a modular SDK for building automated trading bots ("Clawdbots").

---

## 🚀 Quick Start

### 1. Setup (One-time)

```bash
cd ~/workspace/polymarket-tracker
source venv/bin/activate

# Initialize database
python tracker.py init

# Discover top traders
python tracker.py discover

# Take initial snapshot
python tracker.py snapshot

# Calculate alpha scores
python tracker.py calculate-alpha
```

### 2. Start Paper Trading with Clawdbot

```bash
# Run Clawdbot with $10 paper trading
python tracker.py clawdbot --paper --capital 100 --max-position 10
```

### 3. View Dashboard

```bash
# Start web dashboard
python tracker.py server

# Open browser to http://localhost:8000
```

---

## 🤖 For Clawdbot Developers

### What is Clawdbot?

Clawdbot is an automated trading bot system for prediction markets. This platform provides the **SDK and infrastructure** to run Clawdbots with:

- **Multiple strategies** (divergence arbitrage, smart money following, custom)
- **Paper trading** (test with fake money)
- **Live trading** (execute real trades via API)
- **Risk management** (built-in safeguards)
- **Real-time alerts** (Discord, webhooks, console)

### Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                      CLAWDBOT SDK                                │
│                                                                  │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐          │
│  │   Signal     │  │   Strategy   │  │  Execution   │          │
│  │   Detectors  │→ │   Engine     │→ │   Engine     │          │
│  └──────────────┘  └──────────────┘  └──────────────┘          │
│         ↓                  ↓                  ↓                 │
│  ┌─────────────────────────────────────────────────────────┐  │
│  │  • Price Divergence Detector                           │  │
│  │  • Whale Move Detector                                 │  │
│  │  • Smart Money Detector                                │  │
│  │  • YOUR CUSTOM DETECTOR                                │  │
│  └─────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│                    PLATFORM CONNECTORS                           │
│       Polymarket              Kalshi              (More...)      │
└─────────────────────────────────────────────────────────────────┘
```

### Built-in Strategies

#### 1. Divergence Arbitrage (`divergence_arb`)

**What it does:** Detects price differences between Polymarket and Kalshi for the same market.

**When to use:** When you want to arbitrage between platforms.

**How it works:**
1. Scan both platforms every 30 seconds
2. Calculate price divergence
3. Signal when divergence > 5%
4. Buy on cheaper platform, sell when prices converge

**Configuration:**
```json
{
  "strategy": "divergence_arb",
  "min_divergence_pct": 5.0,
  "min_correlation": 0.8
}
```

#### 2. Smart Money Follower (`smart_money`)

**What it does:** Copies trades from top-performing Polymarket traders.

**When to use:** When you want to ride the coattails of successful traders.

**How it works:**
1. Track wallets with high alpha scores
2. Detect when they make large trades
3. Copy their position with delay
4. Size based on their conviction

**Configuration:**
```json
{
  "strategy": "smart_money",
  "track_top_n": 20,
  "min_position_size": 1000
}
```

### Creating a Custom Strategy

1. **Create a new detector:**

```python
# src/clawdbot/strategies/my_strategy.py
from src.clawdbot.core import SignalDetector, Signal, SignalType, SignalStrength
from typing import List
from datetime import datetime

class MySignalDetector(SignalDetector):
    """Your custom signal detection logic."""
    
    def __init__(self):
        super().__init__("MyStrategy")
    
    async def detect(self) -> List[Signal]:
        signals = []
        
        # YOUR LOGIC HERE
        # Example: Scrape news, analyze sentiment, detect patterns
        
        if opportunity_detected:
            signals.append(Signal(
                id=f"my_signal_{int(datetime.utcnow().timestamp())}",
                timestamp=datetime.utcnow(),
                signal_type=SignalType.CUSTOM,
                market_id="market_condition_id",
                market_name="My Market",
                outcome="YES",
                strength=SignalStrength.STRONG,
                confidence_score=0.85,
                source=self.name,
                current_price=0.65,
                target_price=0.75,
                reasoning="Your reasoning here",
                metadata={"custom_data": "value"}
            ))
        
        return signals
```

2. **Create the strategy wrapper:**

```python
from src.clawdbot.core import Strategy, ClawdbotConfig

class MyStrategy(Strategy):
    def __init__(self, config: ClawdbotConfig):
        super().__init__("MyStrategy", config)
        self.add_detector(MySignalDetector())
```

3. **Register it in the CLI:**

```python
# In tracker.py, add to clawdbot command:
if "my_strategy" in config.strategies:
    from src.clawdbot.strategies.my_strategy import MyStrategy
    strategy = MyStrategy(config)
    bot.add_strategy(strategy)
```

4. **Run it:**

```bash
python tracker.py clawdbot --config clawdbot_configs/my_strategy.json
```

### Configuration File Format

Create a JSON config in `clawdbot_configs/`:

```json
{
  "name": "My Awesome Bot",
  "initial_capital": 100,
  "max_position_size": 10,
  "max_positions": 5,
  "max_daily_loss": 30,
  "max_drawdown_pct": 25,
  "min_confidence": 0.65,
  "min_signal_strength": "MEDIUM",
  "paper_trading": true,
  "execution_delay_seconds": 0,
  "strategies": ["divergence_arb", "my_strategy"],
  "platforms": ["polymarket", "kalshi"],
  "alert_webhooks": [],
  "safeguards": {
    "enabled": true,
    "max_trades_per_hour": 10,
    "cooldown_after_loss_minutes": 30
  }
}
```

### Risk Management

Built-in safeguards:

| Setting | Description | Default |
|---------|-------------|---------|
| `max_position_size` | Max $ per trade | $10 |
| `max_positions` | Max concurrent positions | 5 |
| `max_daily_loss` | Stop trading after this loss | $30 |
| `max_drawdown_pct` | Stop if portfolio down % | 25% |
| `min_confidence` | Minimum signal confidence | 0.65 |
| `cooldown_after_loss` | Pause after losing trade | 30 min |

### Execution Modes

#### Paper Trading (Safe)
```bash
python tracker.py clawdbot --paper
```
- Simulates trades
- Tracks P&L
- No real money risk

#### Alert Only (Monitoring)
```python
executor = AlertExecutor(config)
executor.add_handler(discord_webhook)
```
- Sends notifications
- No trading
- Good for validation

#### Live Trading (Requires API Keys)
```bash
# Set environment variables
export POLYMARKET_API_KEY="your_key"
export KALSHI_API_KEY="your_key"

python tracker.py clawdbot --live
```

---

## 📊 CLI Commands

### Core Tracking
| Command | Description |
|---------|-------------|
| `discover` | Find top traders from leaderboard |
| `snapshot` | Capture all trader positions |
| `track` | Continuous tracking loop |
| `reconstruct` | Derive trades from positions |
| `calculate-alpha` | Compute alpha scores |
| `leaderboard` | View top traders |

### Clawdbot Trading
| Command | Description |
|---------|-------------|
| `clawdbot` | Run automated trading bot |
| `divergence-scanner` | Scan for price divergences |
| `whale-watch` | Monitor specific wallet |

### Infrastructure
| Command | Description |
|---------|-------------|
| `server` | Web dashboard (port 8000) |
| `alerts` | Real-time trade alerts |

### Utility
| Command | Description |
|---------|-------------|
| `simulate` | Paper trade single trader |
| `simulate-top` | Paper trade top N traders |
| `run-pipeline` | Run full data pipeline |

---

## 🗂️ Project Structure

```
polymarket-tracker/
├── tracker.py                 # Main CLI entry point
├── run_clawdbot.py           # Example Clawdbot runner
├── requirements.txt          # Python dependencies
├── .env                      # Configuration
├── clawdbot_configs/         # Bot configuration files
│   └── pm_kalshi_divergence.json
├── src/
│   ├── clawdbot/            # 🤖 Clawdbot SDK
│   │   ├── core.py          # Core engine
│   │   ├── strategies/      # Trading strategies
│   │   ├── executors/       # Execution engines
│   │   └── connectors/      # Exchange APIs
│   ├── api/                 # Web dashboard
│   ├── ingestion/           # Data fetching
│   ├── analysis/            # Calculations
│   ├── models/              # Database models
│   └── db/                  # Database setup
├── scripts/                 # Utility scripts
│   └── map_markets.py       # Market mapper
├── static/                  # Web assets
└── README.md                # This file
```

---

## 🔌 API Endpoints

When running `python tracker.py server`:

| Endpoint | Description |
|----------|-------------|
| `GET /` | Dashboard (HTML) |
| `GET /api/stats` | System statistics |
| `GET /api/traders` | List traders |
| `GET /api/traders/{wallet}` | Trader details |
| `GET /api/leaderboard?period=30d` | Alpha rankings |

---

## 📝 Example Workflows

### 1. Research Mode (Track & Analyze)

```bash
# Initial setup
python tracker.py init
python tracker.py discover

# Run continuous tracking (leave this running)
python tracker.py track --interval 300

# View leaderboard anytime
python tracker.py leaderboard --period 30d
```

### 2. Paper Trading Mode (Test Strategies)

```bash
# Map markets first
python scripts/map_markets.py find-matches --save

# Run paper trading bot
python tracker.py clawdbot --paper --capital 100 --max-position 10

# Monitor via web dashboard
python tracker.py server
```

### 3. Live Signal Mode (Alerts Only)

```bash
# Get real-time alerts without trading
python tracker.py divergence-scanner

# Or watch specific whale
python tracker.py whale-watch --wallet 0xabc...
```

### 4. Strategy Development

```bash
# 1. Paper trade single strategy
python tracker.py clawdbot --paper --config my_strategy.json

# 2. Analyze results in dashboard

# 3. Iterate on strategy code

# 4. Repeat until profitable

# 5. Switch to live trading
```

---

## 🐛 Troubleshooting

### Database Issues
```bash
# Reset database
rm polymarket_tracker.db
python tracker.py init
```

### Python Import Errors
```bash
# Ensure virtual environment is active
source venv/bin/activate

# Reinstall dependencies
pip install -r requirements.txt
```

### API Rate Limits
- Polymarket: ~15,000 req/10s (generous)
- Kalshi: ~100 req/min (stricter)
- Built-in rate limiting included

---

## 🔮 Roadmap

- [x] Core tracking infrastructure
- [x] Alpha scoring algorithm
- [x] Clawdbot SDK
- [x] Divergence arbitrage
- [x] Paper trading
- [x] Web dashboard
- [ ] Live trading execution
- [ ] Backtesting framework
- [ ] ML signal detection
- [ ] Mobile app
- [ ] Strategy marketplace

---

## 📚 Additional Documentation

- **Clawdbot SDK Details:** [CLAWDBOT.md](CLAWDBOT.md)
- **API Reference:** See `src/api/server.py`
- **Strategy Examples:** See `src/clawdbot/strategies/`

---

## ⚠️ Disclaimer

This software is for educational purposes. Prediction market trading involves risk. Never trade with money you cannot afford to lose. Past performance does not guarantee future results.

---

Built with ❤️ for the prediction market community.

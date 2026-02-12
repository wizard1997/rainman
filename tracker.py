#!/usr/bin/env python3
"""
Polymarket Trader Tracker CLI

Main entry point for running the tracker.
"""
import asyncio
import logging
import sys
from datetime import datetime, timedelta

import click

from src.db.database import init_db
from src.ingestion.tracker import TraderTracker
from src.analysis.alpha_score import AlphaScoreCalculator
from src.analysis.trade_reconstructor import TradeReconstructor
from src.analysis.paper_trading import PaperTrader, CopyStrategy
from src.alerts.websocket_client import TradeAlertManager, console_alert_handler
from src.db.database import SessionLocal
from src.models import Trader, Trade
from src.api.server import app as fastapi_app
import uvicorn

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler('tracker.log')
    ]
)
logger = logging.getLogger(__name__)


@click.group()
def cli():
    """Polymarket Trader Tracker - Discover and track top traders."""
    pass


@cli.command()
def init():
    """Initialize database tables."""
    logger.info("Initializing database...")
    init_db()
    logger.info("Database initialized successfully!")


@cli.command()
def discover():
    """Discover top traders from Polymarket leaderboard."""
    logger.info("Starting trader discovery...")
    
    async def run():
        tracker = TraderTracker()
        try:
            await tracker.run_discovery()
        finally:
            await tracker.close()
    
    asyncio.run(run())


@cli.command()
@click.option('--interval', default=60, help='Snapshot interval in seconds')
def snapshot(interval):
    """Take a single snapshot of all trader positions."""
    logger.info(f"Taking position snapshot (interval: {interval}s)...")
    
    async def run():
        tracker = TraderTracker()
        try:
            await tracker.run_snapshot_cycle()
        finally:
            await tracker.close()
    
    asyncio.run(run())


@cli.command()
@click.option('--interval', default=60, help='Continuous tracking interval in seconds')
def track(interval):
    """Run continuous tracking loop."""
    logger.info(f"Starting continuous tracking (interval: {interval}s)...")
    logger.info("Press Ctrl+C to stop")
    
    async def run():
        tracker = TraderTracker()
        try:
            await tracker.run_continuous(interval_seconds=interval)
        except KeyboardInterrupt:
            logger.info("Stopping tracker...")
        finally:
            await tracker.close()
    
    asyncio.run(run())


@cli.command()
def reconstruct():
    """Reconstruct trades from position history."""
    logger.info("Starting trade reconstruction...")
    
    db = SessionLocal()
    try:
        reconstructor = TradeReconstructor(db)
        total = reconstructor.reconstruct_all_traders()
        logger.info(f"Reconstruction complete. {total} new trades identified.")
    finally:
        db.close()


@cli.command()
def calculate_alpha():
    """Calculate alpha scores for all traders."""
    logger.info("Calculating alpha scores...")
    
    db = SessionLocal()
    try:
        calculator = AlphaScoreCalculator(db)
        calculator.calculate_all_traders_alpha()
        logger.info("Alpha score calculation complete!")
    finally:
        db.close()


@cli.command()
@click.option('--period', default='30d', help='Time period (7d, 30d, 90d, all)')
@click.option('--limit', default=20, help='Number of traders to show')
def leaderboard(period, limit):
    """Show top traders by alpha score."""
    from tabulate import tabulate
    
    db = SessionLocal()
    try:
        calculator = AlphaScoreCalculator(db)
        top_traders = calculator.get_top_alpha_traders(
            time_period=period,
            limit=limit
        )
        
        if not top_traders:
            click.echo(f"No traders found for period: {period}")
            return
        
        rows = []
        for rank, metric in enumerate(top_traders, 1):
            trader = db.query(Trader).filter(
                Trader.wallet_address == metric.trader_id
            ).first()
            
            rows.append([
                rank,
                trader.username or f"{metric.trader_id[:10]}...",
                f"{metric.alpha_score:.1f}" if metric.alpha_score else "N/A",
                f"${metric.total_pnl:,.2f}" if metric.total_pnl else "$0",
                f"{metric.win_rate:.1%}" if metric.win_rate else "N/A",
                metric.total_trades,
                f"{metric.sharpe_ratio:.2f}" if metric.sharpe_ratio else "N/A"
            ])
        
        headers = ["Rank", "Trader", "Alpha", "P&L", "Win Rate", "Trades", "Sharpe"]
        click.echo(f"\nTop {limit} Traders ({period})\n")
        click.echo(tabulate(rows, headers=headers, tablefmt="simple"))
        click.echo()
        
    finally:
        db.close()


@cli.command()
def run_pipeline():
    """Run full pipeline: discover → snapshot → reconstruct → calculate."""
    logger.info("=" * 50)
    logger.info("Running full pipeline")
    logger.info("=" * 50)
    
    async def run():
        tracker = TraderTracker()
        try:
            # 1. Discover traders
            logger.info("Step 1: Discovering traders...")
            await tracker.run_discovery()
            
            # 2. Snapshot positions
            logger.info("Step 2: Taking position snapshots...")
            await tracker.run_snapshot_cycle()
            
        finally:
            await tracker.close()
        
        # 3. Reconstruct trades (sync)
        logger.info("Step 3: Reconstructing trades...")
        db = SessionLocal()
        try:
            reconstructor = TradeReconstructor(db)
            reconstructor.reconstruct_all_traders()
        finally:
            db.close()
        
        # 4. Calculate alpha scores (sync)
        logger.info("Step 4: Calculating alpha scores...")
        db = SessionLocal()
        try:
            calculator = AlphaScoreCalculator(db)
            calculator.calculate_all_traders_alpha()
        finally:
            db.close()
        
        logger.info("=" * 50)
        logger.info("Pipeline complete!")
        logger.info("=" * 50)
    
    asyncio.run(run())


# ==================== NEW FEATURES ====================

@cli.command()
@click.option('--host', default='0.0.0.0', help='Host to bind to')
@click.option('--port', default=8000, help='Port to bind to')
def server(host, port):
    """Start the web dashboard server."""
    logger.info(f"Starting web server on {host}:{port}")
    uvicorn.run(fastapi_app, host=host, port=port)


@cli.command()
def alerts():
    """Start real-time WebSocket alerts for top traders."""
    logger.info("Starting real-time trade alerts...")
    logger.info("Press Ctrl+C to stop")
    
    async def run():
        from src.db.database import SessionLocal
        
        manager = TradeAlertManager(SessionLocal)
        manager.add_alert_handler(console_alert_handler)
        
        try:
            await manager.run()
        except KeyboardInterrupt:
            logger.info("Stopping alerts...")
    
    asyncio.run(run())


@cli.command()
@click.option('--wallet', required=True, help='Trader wallet address to copy')
@click.option('--days', default=30, help='Number of days to simulate')
@click.option('--capital', default=10000.0, help='Initial capital')
@click.option('--strategy', default='slippage_2', 
              type=click.Choice(['immediate', 'slippage_1', 'slippage_2', 'delay_30s', 'delay_60s']),
              help='Copy strategy')
def simulate(wallet, days, capital, strategy):
    """Simulate paper trading by copying a trader."""
    logger.info(f"Simulating copy-trading {wallet[:15]}...")
    logger.info(f"Strategy: {strategy}, Capital: ${capital:,.2f}, Period: {days} days")
    
    db = SessionLocal()
    try:
        # Map string to enum
        strategy_map = {
            'immediate': CopyStrategy.IMMEDIATE,
            'slippage_1': CopyStrategy.SLIPPAGE_1PCT,
            'slippage_2': CopyStrategy.SLIPPAGE_2PCT,
            'delay_30s': CopyStrategy.DELAY_30S,
            'delay_60s': CopyStrategy.DELAY_60S
        }
        
        paper_trader = PaperTrader(
            db=db,
            strategy=strategy_map[strategy]
        )
        paper_trader.reset(initial_capital=capital)
        
        # Calculate date range
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=days)
        
        # Run simulation
        portfolio = paper_trader.simulate_copying_trader(
            trader_wallet=wallet,
            start_date=start_date,
            end_date=end_date
        )
        
        # Display results
        summary = paper_trader.get_performance_summary()
        
        click.echo("\n" + "=" * 60)
        click.echo(f"📊 PAPER TRADING RESULTS")
        click.echo("=" * 60)
        click.echo(f"Strategy:          {strategy}")
        click.echo(f"Initial Capital:   ${capital:,.2f}")
        click.echo(f"Final Value:       ${summary['current_value']:,.2f}")
        click.echo(f"Total Return:      {summary['total_return_pct']:+.2f}%")
        click.echo(f"Total P&L:         ${summary['total_pnl']:+.2f}")
        click.echo(f"Total Trades:      {summary['total_trades']}")
        click.echo(f"Win Rate:          {summary['win_rate']*100:.1f}%")
        click.echo(f"Win/Loss:          {summary['winning_trades']}/{summary['losing_trades']}")
        click.echo("=" * 60)
        
    finally:
        db.close()


@cli.command()
@click.option('--period', default='30d', help='Time period for top traders')
@click.option('--limit', default=5, help='Number of top traders to simulate')
@click.option('--capital', default=10000.0, help='Initial capital per trader')
def simulate_top(period, limit, capital):
    """Simulate copying the top N traders."""
    logger.info(f"Simulating top {limit} traders over {period}...")
    
    db = SessionLocal()
    try:
        calculator = AlphaScoreCalculator(db)
        top_traders = calculator.get_top_alpha_traders(
            time_period=period,
            limit=limit
        )
        
        click.echo(f"\nSimulating copy-trading for top {len(top_traders)} traders...\n")
        
        for metric in top_traders:
            wallet = metric.trader_id
            username = metric.trader.username if metric.trader else wallet[:12]
            
            click.echo(f"\n{'=' * 60}")
            click.echo(f"Trader: {username}")
            click.echo(f"Alpha Score: {metric.alpha_score:.1f}")
            click.echo(f"{'=' * 60}")
            
            paper_trader = PaperTrader(db=db)
            paper_trader.reset(initial_capital=capital)
            
            paper_trader.simulate_copying_trader(wallet)
            summary = paper_trader.get_performance_summary()
            
            if summary['total_trades'] > 0:
                click.echo(f"Return: {summary['total_return_pct']:+.2f}% | "
                          f"P&L: ${summary['total_pnl']:+.2f} | "
                          f"Trades: {summary['total_trades']} | "
                          f"Win Rate: {summary['win_rate']*100:.1f}%")
            else:
                click.echo("No trades to simulate")
        
    finally:
        db.close()


if __name__ == '__main__':
    cli()


# ==================== CLAWDBOT COMMANDS ====================

@cli.command()
@click.option('--config', default='clawdbot_configs/pm_kalshi_divergence.json', help='Config file path')
@click.option('--paper/--live', default=True, help='Paper trading mode')
@click.option('--capital', default=100.0, help='Initial capital')
@click.option('--max-position', default=10.0, help='Max position size')
def clawdbot(config, paper, capital, max_position):
    """
    Run Clawdbot - automated trading bot.
    
    Example:
        python tracker.py clawdbot --paper --capital 100 --max-position 10
    """
    import asyncio
    from src.clawdbot.core import Clawdbot, ClawdbotConfig
    from src.clawdbot.strategies import DivergenceArbStrategy
    from src.clawdbot.executors import PaperExecutor, AlertExecutor
    
    async def console_alert(alert):
        signal = alert.get("signal", {})
        click.echo(f"\n🚨 ALERT: {signal.get('market', 'Unknown')} | "
                  f"Price: ${signal.get('current_price', 0):.3f} | "
                  f"Confidence: {signal.get('confidence', 0):.0%}")
    
    async def run():
        # Load or create config
        try:
            bot_config = ClawdbotConfig.from_file(config)
        except FileNotFoundError:
            bot_config = ClawdbotConfig(
                name="Clawdbot-Divergence",
                initial_capital=capital,
                max_position_size=max_position,
                max_positions=5,
                paper_trading=paper,
                strategies=["divergence_arb"],
                platforms=["polymarket", "kalshi"]
            )
        
        # Override with CLI args
        bot_config.paper_trading = paper
        bot_config.initial_capital = capital
        bot_config.max_position_size = max_position
        
        click.echo(f"🤖 Starting Clawdbot: {bot_config.name}")
        click.echo(f"Mode: {'PAPER' if paper else 'LIVE'}")
        click.echo(f"Capital: ${capital}")
        click.echo(f"Max Position: ${max_position}")
        click.echo("Press Ctrl+C to stop\n")
        
        # Create bot
        bot = Clawdbot(bot_config)
        bot.add_alert_handler(console_alert)
        
        # Create strategy
        strategy = DivergenceArbStrategy(bot_config)
        
        # Set executor
        if paper:
            executor = PaperExecutor(bot_config)
        else:
            # Would need real execution engine
            executor = AlertExecutor(bot_config)
            executor.add_handler(console_alert)
        
        strategy.set_executor(executor)
        
        # TODO: Load market pairs from DB
        # For now, this is a demo
        
        bot.add_strategy(strategy)
        
        try:
            await bot.run(interval_seconds=30)
        except KeyboardInterrupt:
            click.echo("\n🛑 Stopping Clawdbot...")
            
            if paper and hasattr(executor, 'get_stats'):
                stats = executor.get_stats()
                click.echo(f"\n📊 Paper Trading Results:")
                click.echo(f"Portfolio Value: ${stats['portfolio_value']:.2f}")
                click.echo(f"Total Return: {stats['total_return_pct']:+.2f}%")
                click.echo(f"Win Rate: {stats['win_rate']*100:.1f}%")
    
    asyncio.run(run())


@cli.command()
def divergence_scanner():
    """
    Run divergence scanner between Polymarket and Kalshi.
    
    Scans for price divergences and prints opportunities.
    """
    import asyncio
    from src.clawdbot.connectors import PolymarketConnector, KalshiConnector
    from src.clawdbot.strategies.divergence_arb import PriceDivergenceDetector
    
    async def run():
        click.echo("🔍 Starting Divergence Scanner...")
        click.echo("Press Ctrl+C to stop\n")
        
        pm = PolymarketConnector()
        kalshi = KalshiConnector()
        
        detector = PriceDivergenceDetector(pm, kalshi, min_divergence_pct=3.0)
        
        # TODO: Load market pairs from DB
        # For demo, would need actual mapped markets
        
        try:
            while True:
                signals = await detector.detect()
                
                for signal in signals:
                    click.echo(f"\n🎯 DIVERGENCE: {signal.market_name}")
                    click.echo(f"   Confidence: {signal.confidence_score:.0%}")
                    click.echo(f"   Price: ${signal.current_price:.3f}")
                    click.echo(f"   Target: ${signal.target_price:.3f}")
                    click.echo(f"   Reason: {signal.reasoning}")
                
                await asyncio.sleep(30)
                
        except KeyboardInterrupt:
            click.echo("\nStopped.")
        finally:
            await pm.close()
            await kalshi.close()
    
    asyncio.run(run())


@cli.command()
@click.option('--wallet', required=True, help='Wallet to monitor')
@click.option('--min-size', default=1000.0, help='Minimum position size to alert on')
def whale_watch(wallet, min_size):
    """
    Monitor a specific whale wallet for large moves.
    
    Example:
        python tracker.py whale-watch --wallet 0xabc... --min-size 5000
    """
    import asyncio
    from src.alerts.websocket_client import PolymarketWebSocket
    
    async def run():
        click.echo(f"🐋 Monitoring whale: {wallet[:20]}...")
        click.echo(f"Alert on positions > ${min_size}")
        click.echo("Press Ctrl+C to stop\n")
        
        ws = PolymarketWebSocket()
        
        async def handler(data):
            # Check if trade is from our whale
            maker = data.get("maker", "").lower()
            taker = data.get("taker", "").lower()
            
            if wallet.lower() in [maker, taker]:
                size = float(data.get("size", 0))
                if size >= min_size:
                    side = "BUY" if taker == wallet.lower() else "SELL"
                    click.echo(f"\n🚨 WHALE MOVE!")
                    click.echo(f"   Action: {side}")
                    click.echo(f"   Size: ${size:,.2f}")
                    click.echo(f"   Price: ${data.get('price', 0)}")
                    click.echo(f"   Market: {data.get('market', 'Unknown')}")
        
        ws.add_handler(handler)
        
        try:
            await ws.subscribe("market")
            await ws.listen()
        except KeyboardInterrupt:
            click.echo("\nStopped.")
    
    asyncio.run(run())


# ==================== KALSHI API TEST COMMANDS ====================

@cli.command()
def test_kalshi():
    """
    Test Kalshi API connection with read-only operations.
    
    Verifies:
    - API key authentication
    - Account balance fetch
    - Market data fetch
    - Position fetch (if any)
    
    Safe to run - no trades will be executed.
    """
    import asyncio
    from src.clawdbot.connectors.kalshi import KalshiConnector
    
    async def run_tests():
        click.echo("=" * 70)
        click.echo("🔍 KALSHI API CONNECTION TEST (Read-Only)")
        click.echo("=" * 70)
        
        # Initialize connector with read_only=True (safety)
        connector = KalshiConnector(read_only=True)
        
        if not connector.api_key:
            click.echo("\n❌ ERROR: No API key found!")
            click.echo("Set KALSHI_API_KEY in your .env file")
            return
        
        click.echo(f"\n📋 Configuration:")
        click.echo(f"   Environment: {'DEMO' if connector.use_demo else 'PRODUCTION'}")
        click.echo(f"   Read-Only: {connector.read_only}")
        click.echo(f"   API Key: {connector.api_key[:8]}...{connector.api_key[-4:]}")
        
        # Test 1: Authentication
        click.echo("\n🧪 Test 1: Authentication")
        click.echo("   Connecting to Kalshi...")
        
        auth_success = await connector.authenticate()
        
        if not auth_success:
            click.echo("   ❌ Authentication FAILED")
            click.echo("   Check your API key is valid")
            return
        
        click.echo("   ✅ Authentication SUCCESS")
        
        # Test 2: Fetch Markets
        click.echo("\n🧪 Test 2: Market Data Fetch")
        click.echo("   Fetching open markets...")
        
        markets = await connector.get_markets(status="open", limit=5)
        
        if markets:
            click.echo(f"   ✅ Fetched {len(markets)} markets")
            click.echo("\n   Sample markets:")
            for i, m in enumerate(markets[:3], 1):
                ticker = m.get("ticker", "N/A")
                title = m.get("title", "N/A")[:50]
                yes_bid = m.get("yes_bid", 0)
                yes_ask = m.get("yes_ask", 0)
                click.echo(f"   {i}. {ticker}")
                click.echo(f"      {title}...")
                click.echo(f"      Bid: {yes_bid}c / Ask: {yes_ask}c")
        else:
            click.echo("   ⚠️ No markets fetched (check API permissions)")
        
        # Test 3: Portfolio & Positions
        click.echo("\n🧪 Test 3: Portfolio & Positions")
        click.echo("   Fetching account data...")
        
        portfolio = await connector.get_portfolio()
        positions = await connector.get_positions()
        
        if portfolio:
            balance = portfolio.get("balance", 0)
            click.echo(f"   ✅ Balance: ${balance:,.2f}")
        else:
            click.echo("   ⚠️ Could not fetch portfolio")
        
        if positions:
            click.echo(f"   ✅ Open positions: {len(positions)}")
            for pos in positions[:3]:
                ticker = pos.get("ticker", "N/A")
                size = pos.get("position", 0)
                click.echo(f"      - {ticker}: {size} contracts")
        else:
            click.echo("   ℹ️ No open positions")
        
        # Test 4: Orderbook Fetch
        if markets:
            click.echo("\n🧪 Test 4: Orderbook Fetch")
            test_ticker = markets[0].get("ticker")
            click.echo(f"   Fetching orderbook for {test_ticker}...")
            
            orderbook = await connector.get_market_orderbook(test_ticker)
            
            if orderbook:
                click.echo("   ✅ Orderbook fetched successfully")
                yes_bids = orderbook.get("yes_bids", [])
                yes_asks = orderbook.get("yes_asks", [])
                if yes_bids:
                    click.echo(f"   Best YES bid: {yes_bids[0]}")
                if yes_asks:
                    click.echo(f"   Best YES ask: {yes_asks[0]}")
            else:
                click.echo("   ⚠️ Could not fetch orderbook")
        
        # Summary
        click.echo("\n" + "=" * 70)
        click.echo("📊 TEST SUMMARY")
        click.echo("=" * 70)
        click.echo("✅ Authentication: WORKING")
        click.echo(f"{'✅' if markets else '⚠️'} Market Fetch: {'WORKING' if markets else 'ISSUES'}")
        click.echo(f"{'✅' if portfolio else '⚠️'} Portfolio: {'WORKING' if portfolio else 'ISSUES'}")
        
        click.echo("\n🛡️ SAFETY CHECK:")
        click.echo("   Read-only mode is ENABLED")
        click.echo("   No trades can be executed")
        click.echo("\n✨ Ready for live trading?")
        click.echo("   1. Test in DEMO mode first: KALSHI_USE_DEMO=true")
        click.echo("   2. When ready, set KALSHI_READ_ONLY=false")
        click.echo("   3. Start with small positions")
        
        await connector.close()
    
    asyncio.run(run_tests())


@cli.command()
@click.option('--ticker', required=True, help='Market ticker to check')
def kalshi_price(ticker):
    """Get current price for a Kalshi market."""
    import asyncio
    from src.clawdbot.connectors.kalshi import KalshiConnector
    
    async def run():
        connector = KalshiConnector(read_only=True)
        
        price = await connector.get_price(ticker)
        
        if price is not None:
            click.echo(f"\n📊 {ticker}")
            click.echo(f"   Current price: ${price:.3f} ({price*100:.1f}¢)")
            
            # Also fetch orderbook
            ob = await connector.get_market_orderbook(ticker)
            if ob:
                yes_bids = ob.get("yes_bids", [])
                yes_asks = ob.get("yes_asks", [])
                if yes_bids and yes_asks:
                    spread = yes_asks[0][0] - yes_bids[0][0]
                    click.echo(f"   Bid: {yes_bids[0][0]}¢ / Ask: {yes_asks[0][0]}¢")
                    click.echo(f"   Spread: {spread}¢")
        else:
            click.echo(f"❌ Could not fetch price for {ticker}")
        
        await connector.close()
    
    asyncio.run(run())



if __name__ == '__main__':
    cli()


# ==================== STRATEGY MANAGEMENT COMMANDS ====================

@cli.command()
def list_strategies():
    """List all available trading strategies."""
    from src.clawdbot.strategies import list_available_strategies
    
    strategies = list_available_strategies()
    
    click.echo("\n📊 Available Trading Strategies:")
    click.echo("=" * 60)
    
    for i, name in enumerate(strategies, 1):
        click.echo(f"{i:2}. {name}")
    
    click.echo("\n" + "=" * 60)
    click.echo("\nUse with 'python tracker.py run-strategy <name>'")
    click.echo("Or combine multiple: 'python tracker.py composite'")


@cli.command()
@click.option('--strategy', '-s', required=True, help='Strategy name to run')
@click.option('--paper/--live', default=True, help='Paper trading mode')
@click.option('--capital', default=100.0, help='Initial capital')
@click.option('--max-position', default=10.0, help='Max position size')
@click.option('--markets', help='Comma-separated list of market condition IDs')
def run_strategy(strategy, paper, capital, max_position, markets):
    """
    Run a single trading strategy.
    
    Example:
        python tracker.py run-strategy -s extreme_value --paper
        python tracker.py run-strategy -s momentum --capital 1000
    """
    import asyncio
    from src.clawdbot.core import Clawdbot, ClawdbotConfig
    from src.clawdbot.strategies import get_strategy
    from src.clawdbot.executors import PaperExecutor
    
    async def run():
        # Create config
        config = ClawdbotConfig(
            name=f"Single-Strategy: {strategy}",
            initial_capital=capital,
            max_position_size=max_position,
            paper_trading=paper,
            strategies=[strategy]
        )
        
        # Create strategy
        strategy_instance = get_strategy(strategy, config)
        
        if not strategy_instance:
            click.echo(f"❌ Unknown strategy: {strategy}")
            click.echo("Run 'python tracker.py list-strategies' to see available strategies")
            return
        
        # Add markets if specified
        if markets:
            for market_id in markets.split(","):
                if hasattr(strategy_instance, 'add_market'):
                    strategy_instance.add_market(market_id.strip())
        
        click.echo(f"🚀 Running strategy: {strategy}")
        click.echo(f"Mode: {'PAPER' if paper else 'LIVE'}")
        click.echo(f"Capital: ${capital}")
        click.echo("Press Ctrl+C to stop\n")
        
        # Create bot
        bot = Clawdbot(config)
        
        # Set executor
        executor = PaperExecutor(config)
        strategy_instance.set_executor(executor)
        
        bot.add_strategy(strategy_instance)
        
        try:
            await bot.run(interval_seconds=30)
        except KeyboardInterrupt:
            click.echo("\n🛑 Stopping...")
            stats = bot.get_stats()
            click.echo(f"\n📊 Results: {stats['total_signals']} signals, {stats['executed_signals']} executed")
    
    asyncio.run(run())


@cli.command()
@click.option('--preset', 
              type=click.Choice(['conservative', 'balanced', 'aggressive']),
              default='balanced',
              help='Composite strategy preset')
@click.option('--paper/--live', default=True, help='Paper trading mode')
@click.option('--capital', default=100.0, help='Initial capital')
@click.option('--max-position', default=10.0, help='Max position size')
@click.option('--min-score', default=0.55, help='Minimum composite score to trade')
def composite(preset, paper, capital, max_position, min_score):
    """
    Run the Composite Strategy (combines multiple signals).
    
    The Composite Strategy is the 'secret sauce' - it combines multiple
    strategies and only trades when they agree, increasing confidence.
    
    Presets:
    - conservative: Extreme Value + Correlation (safer, fewer trades)
    - balanced: All major strategies (good mix)
    - aggressive: Momentum + Volatility (more trades, higher risk)
    
    Example:
        python tracker.py composite --preset balanced --paper
        python tracker.py composite --preset conservative --capital 500
    """
    import asyncio
    from src.clawdbot.core import Clawdbot, ClawdbotConfig
    from src.clawdbot.strategies import create_composite_preset
    from src.clawdbot.executors import PaperExecutor
    
    async def run():
        click.echo("=" * 70)
        click.echo(f"🎯 COMPOSITE STRATEGY - {preset.upper()} PRESET")
        click.echo("=" * 70)
        
        # Create config
        config = ClawdbotConfig(
            name=f"Composite-{preset}",
            initial_capital=capital,
            max_position_size=max_position,
            paper_trading=paper,
            strategies=["composite"]
        )
        
        # Create composite strategy
        strategy = create_composite_preset(preset, config)
        
        # Override min score if specified
        if min_score != 0.55:
            strategy.min_score = min_score
        
        # Show configuration
        click.echo(f"\n📋 Configuration:")
        click.echo(f"   Preset: {preset}")
        click.echo(f"   Mode: {'PAPER' if paper else 'LIVE'}")
        click.echo(f"   Capital: ${capital}")
        click.echo(f"   Max Position: ${max_position}")
        click.echo(f"   Min Composite Score: {min_score}")
        
        click.echo(f"\n🧩 Sub-Strategies:")
        for name, weight in strategy.get_strategy_weights().items():
            click.echo(f"   - {name}: {weight:.0%}")
        
        click.echo("\n" + "=" * 70)
        click.echo("Starting bot... Press Ctrl+C to stop\n")
        
        # Create bot
        bot = Clawdbot(config)
        
        # Set executor
        executor = PaperExecutor(config)
        strategy.set_executor(executor)
        
        bot.add_strategy(strategy)
        
        try:
            await bot.run(interval_seconds=30)
        except KeyboardInterrupt:
            click.echo("\n🛑 Stopping Composite Strategy...")
            
            stats = bot.get_stats()
            click.echo("\n" + "=" * 70)
            click.echo("📊 FINAL STATISTICS")
            click.echo("=" * 70)
            click.echo(f"Total Signals Generated: {stats['total_signals']}")
            click.echo(f"Signals Executed: {stats['executed_signals']}")
            click.echo(f"Open Positions: {stats['open_positions']}")
            click.echo(f"Win Rate: {stats['win_rate']*100:.1f}%")
            
            if hasattr(executor, 'get_stats'):
                paper_stats = executor.get_stats()
                click.echo(f"Portfolio Value: ${paper_stats['portfolio_value']:.2f}")
                click.echo(f"Total Return: {paper_stats['total_return_pct']:+.2f}%")
            
            click.echo("=" * 70)
    
    asyncio.run(run())


@cli.command()
@click.option('--strategy', '-s', 'strategies', multiple=True, required=True,
              help='Strategies to combine (use multiple -s flags)')
@click.option('--weights', help='Comma-separated weights (e.g., "0.4,0.3,0.3")')
@click.option('--capital', default=100.0, help='Initial capital')
def multi_strategy(strategies, weights, capital):
    """
    Run a custom multi-strategy configuration.
    
    Example:
        python tracker.py multi-strategy \\
            -s extreme_value -s momentum -s whale \\
            --weights "0.4,0.35,0.25"
    """
    import asyncio
    from src.clawdbot.core import Clawdbot, ClawdbotConfig
    from src.clawdbot.strategies import CompositeStrategy
    from src.clawdbot.executors import PaperExecutor
    
    async def run():
        strategies_list = list(strategies)
        
        # Parse weights
        if weights:
            weight_list = [float(w) for w in weights.split(",")]
        else:
            # Equal weights
            weight_list = [1.0 / len(strategies_list)] * len(strategies_list)
        
        # Create weight dict
        weight_dict = dict(zip(strategies_list, weight_list))
        
        click.echo(f"🚀 Running Custom Multi-Strategy")
        click.echo(f"Strategies: {', '.join(strategies_list)}")
        click.echo(f"Weights: {weight_dict}")
        
        config = ClawdbotConfig(
            name="Custom-Multi",
            initial_capital=capital,
            paper_trading=True
        )
        
        strategy = CompositeStrategy(
            config=config,
            sub_strategy_names=strategies_list,
            weights=weight_dict
        )
        
        bot = Clawdbot(config)
        executor = PaperExecutor(config)
        strategy.set_executor(executor)
        bot.add_strategy(strategy)
        
        try:
            await bot.run(interval_seconds=30)
        except KeyboardInterrupt:
            click.echo("\nStopped.")
    
    asyncio.run(run())



# ==================== DAILY GRIND STRATEGY COMMAND ====================

@cli.command()
@click.option('--capital', default=300.0, help='Initial capital')
@click.option('--position-size', default=15.0, help='Position size per trade')
@click.option('--max-trades', default=50, help='Max trades per day')
@click.option('--profit-target', default=2.0, help='Profit target in cents')
@click.option('--stop-loss', default=1.5, help='Stop loss in cents')
@click.option('--scan-interval', default=30, help='Scan interval in seconds')
@click.option('--min-score', default=0.60, help='Minimum signal score (0-1)')
def daily_grind(capital, position_size, max_trades, profit_target, stop_loss, 
                scan_interval, min_score):
    """
    Run the Daily Grind strategy - high frequency, small edge trading.
    
    Designed for 20-50 trades/day with tight profit targets:
    - Win 55% at 2¢ profit
    - Lose 45% at 1.5¢ loss  
    - Net: ~$8-15/day on $300 capital
    
    Entry signals (need 2 of 3):
    1. Order book imbalance > 2:1
    2. Price deviation from VWAP > 1¢
    3. Volume spike > 200%
    
    Risk Management:
    - Max 50 trades/day
    - Stop if down $10
    - 5-min cooldown between signals
    
    Example:
        python tracker.py daily-grind --capital 500 --position-size 20
    """
    import asyncio
    from src.clawdbot.core import Clawdbot, ClawdbotConfig
    from src.clawdbot.strategies import DailyGrindStrategy
    from src.clawdbot.executors import PaperExecutor
    
    async def run():
        click.echo("=" * 70)
        click.echo("💰 DAILY GRIND STRATEGY")
        click.echo("=" * 70)
        click.echo(f"Capital: ${capital}")
        click.echo(f"Position Size: ${position_size}")
        click.echo(f"Profit Target: {profit_target}¢")
        click.echo(f"Stop Loss: {stop_loss}¢")
        click.echo(f"Max Trades/Day: {max_trades}")
        click.echo(f"Scan Interval: {scan_interval}s")
        click.echo(f"Min Score: {min_score}")
        click.echo("=" * 70)
        click.echo("\n🚀 Starting Daily Grind...")
        click.echo("📊 Expected: 20-50 trades/day, ~$8-15 profit")
        click.echo("⚠️  This is PAPER TRADING mode (no real money)")
        click.echo("Press Ctrl+C to stop\n")
        
        # Create config
        config = ClawdbotConfig(
            name="DailyGrind",
            initial_capital=capital,
            max_position_size=position_size,
            max_positions=5,
            paper_trading=True,
            min_confidence=min_score,
            strategies=["daily_grind"]
        )
        
        # Create strategy
        strategy = DailyGrindStrategy(
            config=config,
            scan_interval=scan_interval,
            profit_target=profit_target / 100,  # Convert cents to decimal
            stop_loss=stop_loss / 100,
            min_score=min_score
        )
        
        # TODO: Load active markets from database
        # For now, strategy will need markets added manually or from config
        
        # Create bot
        bot = Clawdbot(config)
        
        # Set up paper executor
        executor = PaperExecutor(config)
        strategy.set_executor(executor)
        
        bot.add_strategy(strategy)
        
        # Alert handler
        async def grind_alert(signal):
            s = signal.get("signal", {})
            click.echo(f"\n🎯 [{datetime.utcnow().strftime('%H:%M:%S')}] "
                      f"{s.get('market', 'Unknown')[:20]}... | "
                      f"Score: {s.get('confidence', 0):.0%} | "
                      f"{s.get('outcome', 'Unknown')}")
        
        bot.add_alert_handler(grind_alert)
        
        # Run
        try:
            await bot.run(interval_seconds=scan_interval)
        except KeyboardInterrupt:
            click.echo("\n🛑 Stopping Daily Grind...")
            
            # Show final stats
            stats = bot.get_stats()
            daily_stats = strategy.get_daily_stats()
            
            click.echo("\n" + "=" * 70)
            click.echo("📊 DAILY GRIND RESULTS")
            click.echo("=" * 70)
            click.echo(f"Signals Generated: {stats['total_signals']}")
            click.echo(f"Signals Executed: {stats['executed_signals']}")
            click.echo(f"Signals Today: {daily_stats['signals_today']}")
            click.echo(f"Markets Monitored: {daily_stats['markets_monitored']}")
            click.echo(f"Win Rate: {stats['win_rate']*100:.1f}%")
            
            if hasattr(executor, 'get_stats'):
                paper = executor.get_stats()
                click.echo(f"\n💰 Portfolio Value: ${paper['portfolio_value']:.2f}")
                click.echo(f"Total Return: {paper['total_return_pct']:+.2f}%")
                click.echo(f"Total Trades: {paper['total_trades']}")
                click.echo(f"Winners: {paper['winners']} / Losers: {paper['losers']}")
            
            click.echo("=" * 70)
    
    asyncio.run(run())


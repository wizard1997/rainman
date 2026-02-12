#!/usr/bin/env python3
"""
Example Clawdbot runner.

This demonstrates how to use the Clawdbot SDK with:
- Divergence arbitrage strategy
- Paper trading executor
- Alert notifications
- $10 position sizing
"""
import asyncio
import logging
import sys
from datetime import datetime

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)


async def console_alert_handler(alert):
    """Print alerts to console."""
    signal = alert.get("signal", {})
    
    print("\n" + "=" * 70)
    print(f"🚨 CLAWDBOT ALERT - {datetime.utcnow().strftime('%H:%M:%S')}")
    print("=" * 70)
    print(f"Type: {alert.get('type')}")
    print(f"Market: {signal.get('market', 'Unknown')}")
    print(f"Signal: {signal.get('type', 'Unknown')}")
    print(f"Strength: {signal.get('strength', 'Unknown')} ({signal.get('confidence', 0):.0%} confidence)")
    print(f"Current Price: ${signal.get('current_price', 0):.3f}")
    print(f"Suggested Action: {alert.get('action', 'Unknown')}")
    print(f"Suggested Size: ${alert.get('size_suggestion', 0):.2f}")
    print("=" * 70 + "\n")


async def main():
    """Run the Clawdbot."""
    from src.clawdbot.core import Clawdbot, ClawdbotConfig
    from src.clawdbot.strategies import DivergenceArbStrategy
    from src.clawdbot.executors import PaperExecutor, AlertExecutor
    
    # Load or create config
    try:
        config = ClawdbotConfig.from_file("clawdbot_configs/pm_kalshi_divergence.json")
        logger.info(f"Loaded config: {config.name}")
    except FileNotFoundError:
        # Create default config for $10 paper trading
        config = ClawdbotConfig(
            name="PM-Kalshi Divergence Bot",
            initial_capital=100.0,
            max_position_size=10.0,  # $10 max per position
            max_positions=5,
            max_daily_loss=30.0,
            max_drawdown_pct=25.0,
            min_confidence=0.65,
            min_signal_strength="MEDIUM",
            paper_trading=True,
            strategies=["divergence_arb"],
            platforms=["polymarket", "kalshi"]
        )
        config.to_file("clawdbot_configs/pm_kalshi_divergence.json")
        logger.info("Created default config")
    
    # Create bot
    bot = Clawdbot(config)
    
    # Add alert handler
    bot.add_alert_handler(console_alert_handler)
    
    # Create strategy
    divergence_strategy = DivergenceArbStrategy(config)
    
    # Add executors
    # Mode 1: Paper trading only
    paper_executor = PaperExecutor(config)
    divergence_strategy.set_executor(paper_executor)
    
    # Mode 2: Alert + Paper (uncomment to enable both)
    # alert_executor = AlertExecutor(config)
    # alert_executor.add_handler(console_alert_handler)
    # divergence_strategy.set_executor(alert_executor)
    
    # Add market pairs to track
    # In real usage, load these from database or API
    divergence_strategy.add_market_pair(
        pm_condition_id="0xdd22472e552920b8438158ea7238bfadfa4f736aa4cee91a6b86c39ead110917",
        kalshi_ticker="KXEXAMPLE-250131"
    )
    
    # Add strategy to bot
    bot.add_strategy(divergence_strategy)
    
    # Run
    logger.info("=" * 70)
    logger.info("🤖 CLAWDBOT STARTING")
    logger.info("=" * 70)
    logger.info(f"Name: {config.name}")
    logger.info(f"Mode: {'PAPER' if config.paper_trading else 'LIVE'}")
    logger.info(f"Capital: ${config.initial_capital}")
    logger.info(f"Max Position: ${config.max_position_size}")
    logger.info(f"Strategies: {len(bot.strategies)}")
    logger.info("=" * 70)
    
    try:
        await bot.run(interval_seconds=30)
    except KeyboardInterrupt:
        logger.info("\n🛑 Shutting down Clawdbot...")
        
        # Print final stats
        stats = bot.get_stats()
        paper_stats = paper_executor.get_stats()
        
        logger.info("\n" + "=" * 70)
        logger.info("📊 FINAL STATISTICS")
        logger.info("=" * 70)
        logger.info(f"Total Signals: {stats['total_signals']}")
        logger.info(f"Executed: {stats['executed_signals']}")
        logger.info(f"Open Positions: {stats['open_positions']}")
        logger.info(f"Portfolio Value: ${paper_stats['portfolio_value']:.2f}")
        logger.info(f"Total Return: {paper_stats['total_return_pct']:+.2f}%")
        logger.info(f"Win Rate: {paper_stats['win_rate']*100:.1f}%")
        logger.info("=" * 70)


if __name__ == "__main__":
    asyncio.run(main())

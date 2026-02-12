"""Trading strategies for Clawdbot."""

# Individual strategies
from src.clawdbot.strategies.divergence_arb import DivergenceArbStrategy
from src.clawdbot.strategies.smart_money_follower import SmartMoneyFollowerStrategy
from src.clawdbot.strategies.extreme_value import ExtremeValueStrategy
from src.clawdbot.strategies.momentum import MomentumStrategy
from src.clawdbot.strategies.correlation import CorrelationStrategy
from src.clawdbot.strategies.volatility import VolatilityStrategy
from src.clawdbot.strategies.daily_grind import DailyGrindStrategy

# Composite and registry
from src.clawdbot.strategies.composite import CompositeStrategy, create_composite_preset
from src.clawdbot.strategies.registry import StrategyRegistry, get_strategy, list_available_strategies

__all__ = [
    # Individual strategies
    "DivergenceArbStrategy",
    "SmartMoneyFollowerStrategy", 
    "ExtremeValueStrategy",
    "MomentumStrategy",
    "CorrelationStrategy",
    "VolatilityStrategy",
    "DailyGrindStrategy",
    
    # Composite and registry
    "CompositeStrategy",
    "create_composite_preset",
    "StrategyRegistry",
    "get_strategy",
    "list_available_strategies",
]

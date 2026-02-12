"""
Strategy Registry - Factory for all trading strategies.

Allows dynamic loading and composition of strategies.
"""
import logging
from typing import Dict, Type, List, Optional

from src.clawdbot.core import Strategy, ClawdbotConfig

# Import all strategies
from src.clawdbot.strategies.divergence_arb import DivergenceArbStrategy
from src.clawdbot.strategies.smart_money_follower import SmartMoneyFollowerStrategy
from src.clawdbot.strategies.extreme_value import ExtremeValueStrategy
from src.clawdbot.strategies.momentum import MomentumStrategy
from src.clawdbot.strategies.correlation import CorrelationStrategy
from src.clawdbot.strategies.volatility import VolatilityStrategy
from src.clawdbot.strategies.daily_grind import DailyGrindStrategy

logger = logging.getLogger(__name__)


class StrategyRegistry:
    """Registry of available strategies."""
    
    _strategies: Dict[str, Type[Strategy]] = {
        # Built-in strategies
        "divergence_arb": DivergenceArbStrategy,
        "smart_money": SmartMoneyFollowerStrategy,
        "extreme_value": ExtremeValueStrategy,
        "momentum": MomentumStrategy,
        "correlation": CorrelationStrategy,
        "volatility": VolatilityStrategy,
        "daily_grind": DailyGrindStrategy,
    }
    
    @classmethod
    def register(cls, name: str, strategy_class: Type[Strategy]):
        """Register a new strategy."""
        cls._strategies[name] = strategy_class
        logger.info(f"Registered strategy: {name}")
    
    @classmethod
    def get(cls, name: str) -> Optional[Type[Strategy]]:
        """Get strategy class by name."""
        return cls._strategies.get(name)
    
    @classmethod
    def list_strategies(cls) -> List[str]:
        """List all registered strategies."""
        return list(cls._strategies.keys())
    
    @classmethod
    def create(cls, name: str, config: ClawdbotConfig, **kwargs) -> Optional[Strategy]:
        """Create a strategy instance."""
        strategy_class = cls.get(name)
        if strategy_class is None:
            logger.error(f"Unknown strategy: {name}")
            return None
        
        try:
            return strategy_class(config, **kwargs)
        except Exception as e:
            logger.error(f"Error creating strategy {name}: {e}")
            return None
    
    @classmethod
    def create_all(cls, 
                   strategy_names: List[str], 
                   config: ClawdbotConfig,
                   strategy_configs: Optional[Dict] = None) -> List[Strategy]:
        """Create multiple strategies."""
        strategies = []
        strategy_configs = strategy_configs or {}
        
        for name in strategy_names:
            kwargs = strategy_configs.get(name, {})
            strategy = cls.create(name, config, **kwargs)
            if strategy:
                strategies.append(strategy)
        
        return strategies


# Convenience function for creating strategies
def get_strategy(name: str, config: ClawdbotConfig, **kwargs) -> Optional[Strategy]:
    """Get a strategy by name."""
    return StrategyRegistry.create(name, config, **kwargs)


def list_available_strategies() -> List[str]:
    """List all available strategies."""
    return StrategyRegistry.list_strategies()

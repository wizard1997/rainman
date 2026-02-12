"""
Composite Strategy - The Secret Sauce

Combines multiple signals into a weighted conviction score.
Only trades when multiple strategies agree.
"""
import logging
from typing import List, Dict, Tuple, Optional
from dataclasses import dataclass
from datetime import datetime

from src.clawdbot.core import (
    Strategy, Signal, SignalType, SignalStrength,
    ClawdbotConfig
)
from src.clawdbot.strategies.registry import StrategyRegistry

logger = logging.getLogger(__name__)


@dataclass
class WeightedSignal:
    """A signal with its strategy weight."""
    signal: Signal
    strategy_name: str
    weight: float
    score: float  # confidence * weight


class CompositeStrategy(Strategy):
    """
    Composite strategy that combines multiple sub-strategies.
    
    The key insight: When multiple independent strategies
    signal the same trade, confidence increases exponentially.
    
    Example scoring:
    - Extreme Value: 0.85 confidence * 0.30 weight = 0.255
    - Momentum: 0.80 confidence * 0.25 weight = 0.200
    - Whale Copy: 0.75 confidence * 0.25 weight = 0.188
    - Correlation: 0.70 confidence * 0.20 weight = 0.140
    
    Total Score: 0.783 (Strong signal!)
    
    Thresholds:
    - Score < 0.50: No trade
    - Score 0.50-0.70: Small position
    - Score 0.70-0.85: Medium position
    - Score > 0.85: Large position (conviction)
    """
    
    def __init__(self, 
                 config: ClawdbotConfig,
                 sub_strategy_names: List[str] = None,
                 weights: Dict[str, float] = None,
                 min_composite_score: float = 0.55,
                 strategy_configs: Dict = None):
        super().__init__("Composite", config)
        
        # Default sub-strategies
        self.sub_strategy_names = sub_strategy_names or [
            "extreme_value",
            "momentum",
            "divergence_arb"
        ]
        
        # Default weights (must sum to 1.0)
        self.weights = weights or {
            "extreme_value": 0.35,
            "momentum": 0.30,
            "divergence_arb": 0.20,
            "smart_money": 0.15,
        }
        
        self.min_score = min_composite_score
        self.strategy_configs = strategy_configs or {}
        
        # Create sub-strategies
        self.sub_strategies: List[Strategy] = []
        self._init_sub_strategies()
    
    def _init_sub_strategies(self):
        """Initialize all sub-strategies."""
        for name in self.sub_strategy_names:
            weight = self.weights.get(name, 0.20)
            kwargs = self.strategy_configs.get(name, {})
            
            strategy = StrategyRegistry.create(
                name, 
                self.config,
                **kwargs
            )
            
            if strategy:
                self.sub_strategies.append(strategy)
                logger.info(f"Added sub-strategy: {name} (weight: {weight})")
            else:
                logger.warning(f"Failed to create strategy: {name}")
    
    async def run_cycle(self) -> List[Signal]:
        """
        Run all sub-strategies and composite their signals.
        """
        # Collect all signals from sub-strategies
        all_signals: List[WeightedSignal] = []
        
        for strategy in self.sub_strategies:
            try:
                signals = await strategy.run_cycle()
                
                for signal in signals:
                    weight = self.weights.get(strategy.name, 0.20)
                    score = signal.confidence_score * weight
                    
                    all_signals.append(WeightedSignal(
                        signal=signal,
                        strategy_name=strategy.name,
                        weight=weight,
                        score=score
                    ))
                    
            except Exception as e:
                logger.error(f"Error in sub-strategy {strategy.name}: {e}")
        
        # Group signals by market
        market_signals: Dict[str, List[WeightedSignal]] = {}
        for ws in all_signals:
            market_id = ws.signal.market_id
            if market_id not in market_signals:
                market_signals[market_id] = []
            market_signals[market_id].append(ws)
        
        # Composite signals for each market
        composite_signals = []
        for market_id, signals in market_signals.items():
            composite = self._composite_signals(market_id, signals)
            if composite:
                composite_signals.append(composite)
        
        return composite_signals
    
    def _composite_signals(self, 
                           market_id: str, 
                           signals: List[WeightedSignal]) -> Optional[Signal]:
        """
        Combine multiple signals into one composite signal.
        """
        if not signals:
            return None
        
        # Calculate total score
        total_score = sum(s.score for s in signals)
        
        # Check threshold
        if total_score < self.min_score:
            return None
        
        # Use the strongest individual signal as base
        strongest = max(signals, key=lambda s: s.score)
        base_signal = strongest.signal
        
        # Build composite reasoning
        reasoning_parts = []
        for ws in signals:
            reasoning_parts.append(
                f"{ws.strategy_name}: {ws.signal.strength.name} "
                f"(conf: {ws.signal.confidence_score:.0%}, weight: {ws.weight})"
            )
        
        # Determine composite strength
        if total_score >= 0.80:
            composite_strength = SignalStrength.CONVICTION
        elif total_score >= 0.65:
            composite_strength = SignalStrength.STRONG
        elif total_score >= 0.55:
            composite_strength = SignalStrength.MEDIUM
        else:
            composite_strength = SignalStrength.WEAK
        
        # Create composite signal
        return Signal(
            id=f"composite_{market_id[:8]}_{int(datetime.utcnow().timestamp())}",
            timestamp=datetime.utcnow(),
            signal_type=SignalType.CUSTOM,
            market_id=market_id,
            market_name=base_signal.market_name,
            outcome=base_signal.outcome,
            strength=composite_strength,
            confidence_score=min(0.95, total_score),
            source="Composite",
            current_price=base_signal.current_price,
            target_price=base_signal.target_price,
            entry_threshold=base_signal.entry_threshold,
            exit_threshold=base_signal.exit_threshold,
            metadata={
                "strategy": "composite",
                "composite_score": total_score,
                "num_signals": len(signals),
                "contributing_strategies": [ws.strategy_name for ws in signals],
                "individual_scores": {ws.strategy_name: ws.score for ws in signals}
            },
            reasoning=(
                f"COMPOSITE SIGNAL (Score: {total_score:.2f}): "
                f"Multiple strategies agree on {base_signal.market_name}.\n"
                f"Contributors: {', '.join(reasoning_parts)}"
            ),
            supporting_data={
                "individual_signals": [s.signal.to_dict() for s in signals]
            }
        )
    
    def get_strategy_weights(self) -> Dict[str, float]:
        """Get current strategy weights."""
        return self.weights.copy()
    
    def update_weight(self, strategy_name: str, weight: float):
        """Update weight for a strategy."""
        if strategy_name in self.weights:
            self.weights[strategy_name] = weight
            logger.info(f"Updated weight for {strategy_name}: {weight}")
        else:
            logger.warning(f"Unknown strategy: {strategy_name}")
    
    def get_performance_by_strategy(self) -> Dict[str, dict]:
        """Get performance metrics for each sub-strategy."""
        # Would track actual performance
        # Placeholder for now
        return {
            strategy.name: {
                "signals_generated": 0,
                "win_rate": 0.0
            }
            for strategy in self.sub_strategies
        }


# Preset composite configurations
COMPOSITE_PRESETS = {
    "conservative": {
        "strategies": ["extreme_value", "correlation"],
        "weights": {"extreme_value": 0.60, "correlation": 0.40},
        "min_score": 0.60
    },
    "balanced": {
        "strategies": ["extreme_value", "momentum", "divergence_arb", "smart_money"],
        "weights": {
            "extreme_value": 0.30,
            "momentum": 0.25,
            "divergence_arb": 0.25,
            "smart_money": 0.20
        },
        "min_score": 0.55
    },
    "aggressive": {
        "strategies": ["momentum", "volatility", "smart_money"],
        "weights": {
            "momentum": 0.35,
            "volatility": 0.35,
            "smart_money": 0.30
        },
        "min_score": 0.50
    }
}


def create_composite_preset(preset_name: str, config: ClawdbotConfig) -> CompositeStrategy:
    """Create a composite strategy from preset."""
    preset = COMPOSITE_PRESETS.get(preset_name, COMPOSITE_PRESETS["balanced"])
    
    return CompositeStrategy(
        config=config,
        sub_strategy_names=preset["strategies"],
        weights=preset["weights"],
        min_composite_score=preset["min_score"]
    )

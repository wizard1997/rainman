"""Alpha score calculation - proprietary ranking algorithm."""
import logging
import math
from typing import List, Dict, Any, Optional
from datetime import datetime, timedelta

import numpy as np
from sqlalchemy.orm import Session
from sqlalchemy import func

from src.models import Trader, PositionSnapshot, Trade, TraderMetrics, TradeStatus

logger = logging.getLogger(__name__)


class AlphaScoreCalculator:
    """
    Calculate proprietary alpha scores for traders.
    
    This is a key moat - the raw data is public, but the scoring is proprietary.
    """
    
    def __init__(self, db: Session):
        self.db = db
    
    def calculate_sharpe_ratio(
        self,
        returns: List[float],
        risk_free_rate: float = 0.0
    ) -> Optional[float]:
        """
        Calculate annualized Sharpe ratio.
        
        Sharpe = (Mean Return - Risk Free Rate) / Std Dev of Returns
        """
        if len(returns) < 10:
            return None
        
        returns_array = np.array(returns)
        
        # Handle edge cases
        if np.std(returns_array) == 0:
            return None
        
        sharpe = (np.mean(returns_array) - risk_free_rate) / np.std(returns_array)
        
        # Annualize (assuming daily returns)
        # Sharpe_annualized = Sharpe_daily * sqrt(365)
        sharpe_annualized = sharpe * np.sqrt(365)
        
        return float(sharpe_annualized)
    
    def calculate_max_drawdown(self, equity_curve: List[float]) -> Optional[float]:
        """
        Calculate maximum drawdown from peak.
        
        Returns negative number (e.g., -0.25 means 25% drawdown).
        """
        if len(equity_curve) < 2:
            return None
        
        equity = np.array(equity_curve)
        running_max = np.maximum.accumulate(equity)
        drawdown = (equity - running_max) / running_max
        
        return float(np.min(drawdown))
    
    def calculate_profit_factor(
        self,
        winning_trades: List[float],
        losing_trades: List[float]
    ) -> Optional[float]:
        """
        Calculate profit factor: Gross Profit / Gross Loss
        
        > 1.5 is good, > 2.0 is excellent
        """
        gross_profit = sum(winning_trades) if winning_trades else 0
        gross_loss = abs(sum(losing_trades)) if losing_trades else 0
        
        if gross_loss == 0:
            return gross_profit if gross_profit > 0 else None
        
        return gross_profit / gross_loss
    
    def calculate_alpha_score_v1(
        self,
        metrics: TraderMetrics,
        recency_weight: float = 0.3
    ) -> float:
        """
        Version 1 of Alpha Score.
        
        Combines multiple factors into a single 0-100 score.
        """
        scores = []
        weights = []
        
        # 1. Risk-adjusted return (Sharpe) - 30%
        if metrics.sharpe_ratio is not None:
            # Normalize: Sharpe 0-3 maps to 0-100
            sharpe_score = min(max(metrics.sharpe_ratio, 0), 3) / 3 * 100
            scores.append(sharpe_score)
            weights.append(0.30)
        
        # 2. Consistency (Win Rate) - 20%
        if metrics.win_rate is not None:
            win_rate_score = metrics.win_rate * 100
            # Penalize very low trade counts
            if metrics.total_trades < 10:
                win_rate_score *= 0.5
            scores.append(win_rate_score)
            weights.append(0.20)
        
        # 3. Profit factor - 20%
        if metrics.profit_factor is not None:
            # PF 0-2 maps to 0-100
            pf_score = min(metrics.profit_factor, 2) / 2 * 100
            scores.append(pf_score)
            weights.append(0.20)
        
        # 4. Absolute return - 15%
        if metrics.percent_return is not None:
            # Return 0-100% maps to 0-100
            return_score = min(max(metrics.percent_return, 0), 100)
            scores.append(return_score)
            weights.append(0.15)
        
        # 5. Risk management (drawdown) - 15%
        if metrics.max_drawdown is not None:
            # Lower drawdown is better. -50% drawdown = 0 score, 0% = 100 score
            dd_score = (1 + max(metrics.max_drawdown, -0.5) / 0.5) * 100
            scores.append(dd_score)
            weights.append(0.15)
        
        if not scores:
            return 0.0
        
        # Normalize weights to sum to 1
        total_weight = sum(weights)
        normalized_weights = [w / total_weight for w in weights]
        
        # Calculate weighted average
        alpha_score = sum(s * w for s, w in zip(scores, normalized_weights))
        
        return round(alpha_score, 2)
    
    def calculate_trader_metrics(
        self,
        wallet_address: str,
        time_period: str = "30d"
    ) -> Optional[TraderMetrics]:
        """
        Calculate comprehensive metrics for a trader.
        """
        # Determine time window
        now = datetime.utcnow()
        if time_period == "7d":
            start_time = now - timedelta(days=7)
        elif time_period == "30d":
            start_time = now - timedelta(days=30)
        elif time_period == "90d":
            start_time = now - timedelta(days=90)
        else:  # "all"
            start_time = datetime(2020, 1, 1)
        
        # Get position snapshots in time window
        positions = self.db.query(PositionSnapshot).filter(
            PositionSnapshot.trader_id == wallet_address,
            PositionSnapshot.snapshot_time >= start_time
        ).all()
        
        if not positions:
            logger.debug(f"No positions for {wallet_address[:10]}... in {time_period}")
            return None
        
        # Get trades in time window
        trades = self.db.query(Trade).filter(
            Trade.trader_id == wallet_address,
            Trade.entry_time >= start_time
        ).all()
        
        # Calculate metrics
        metrics = TraderMetrics(
            trader_id=wallet_address,
            time_period=time_period,
            calculated_at=now
        )
        
        # P&L from latest positions
        latest_positions = {}
        for pos in positions:
            if pos.market_id not in latest_positions or \
               pos.snapshot_time > latest_positions[pos.market_id].snapshot_time:
                latest_positions[pos.market_id] = pos
        
        total_pnl = sum(p.total_pnl for p in latest_positions.values() if p.total_pnl)
        realized_pnl = sum(p.realized_pnl for p in latest_positions.values() if p.realized_pnl)
        unrealized_pnl = sum(p.unrealized_pnl for p in latest_positions.values() if p.unrealized_pnl)
        
        metrics.total_pnl = total_pnl
        metrics.realized_pnl = realized_pnl
        metrics.unrealized_pnl = unrealized_pnl
        
        # Trade statistics
        if trades:
            closed_trades = [t for t in trades if t.status == TradeStatus.CLOSED]
            winning_trades = [t for t in closed_trades if t.realized_pnl and t.realized_pnl > 0]
            losing_trades = [t for t in closed_trades if t.realized_pnl and t.realized_pnl <= 0]
            
            metrics.total_trades = len(trades)
            metrics.winning_trades = len(winning_trades)
            metrics.losing_trades = len(losing_trades)
            
            if closed_trades:
                metrics.win_rate = len(winning_trades) / len(closed_trades)
                
                # Average returns
                returns = [t.percent_return for t in closed_trades if t.percent_return]
                if returns:
                    metrics.avg_trade_return = np.mean(returns)
                
                win_returns = [t.realized_pnl for t in winning_trades if t.realized_pnl]
                loss_returns = [t.realized_pnl for t in losing_trades if t.realized_pnl]
                
                if win_returns:
                    metrics.avg_winning_trade = np.mean(win_returns)
                if loss_returns:
                    metrics.avg_losing_trade = np.mean(loss_returns)
                
                # Profit factor
                metrics.profit_factor = self.calculate_profit_factor(win_returns, loss_returns)
            
            # Average hold time
            hold_times = [t.hold_duration_hours for t in closed_trades if t.hold_duration_hours]
            if hold_times:
                metrics.avg_hold_time_hours = np.mean(hold_times)
        
        # Calculate Sharpe ratio from daily P&L changes
        # Group positions by date and calculate daily P&L
        daily_pnl = {}
        for pos in positions:
            date_key = pos.snapshot_time.date()
            if date_key not in daily_pnl:
                daily_pnl[date_key] = 0
            daily_pnl[date_key] += pos.total_pnl or 0
        
        if len(daily_pnl) >= 7:
            daily_returns = list(daily_pnl.values())
            # Normalize by some capital assumption (simplified)
            capital_estimate = max(abs(total_pnl) * 3, 1000)  # Rough estimate
            normalized_returns = [r / capital_estimate for r in daily_returns]
            metrics.sharpe_ratio = self.calculate_sharpe_ratio(normalized_returns)
        
        # Calculate Alpha Score
        metrics.alpha_score = self.calculate_alpha_score_v1(metrics)
        
        return metrics
    
    def calculate_all_traders_alpha(self, time_periods: List[str] = None):
        """
        Calculate metrics and alpha scores for all tracked traders.
        """
        if time_periods is None:
            time_periods = ["7d", "30d", "90d", "all"]
        
        traders = self.db.query(Trader).filter(Trader.is_tracked == True).all()
        
        logger.info(f"Calculating alpha scores for {len(traders)} traders")
        
        for trader in traders:
            for period in time_periods:
                try:
                    metrics = self.calculate_trader_metrics(trader.wallet_address, period)
                    
                    if metrics:
                        # Delete existing metrics for this trader/period
                        self.db.query(TraderMetrics).filter(
                            TraderMetrics.trader_id == trader.wallet_address,
                            TraderMetrics.time_period == period
                        ).delete()
                        
                        self.db.add(metrics)
                
                except Exception as e:
                    logger.error(f"Failed to calculate metrics for {trader.wallet_address}: {e}")
            
            # Commit every trader to avoid large transactions
            self.db.commit()
        
        # Calculate rankings
        self._update_alpha_rankings()
        
        logger.info("Alpha score calculation complete")
    
    def _update_alpha_rankings(self):
        """Update alpha_rank field based on alpha_score."""
        for period in ["7d", "30d", "90d", "all"]:
            metrics = self.db.query(TraderMetrics).filter(
                TraderMetrics.time_period == period
            ).order_by(TraderMetrics.alpha_score.desc()).all()
            
            for rank, metric in enumerate(metrics, 1):
                metric.alpha_rank = rank
            
            self.db.commit()
    
    def get_top_alpha_traders(
        self,
        time_period: str = "30d",
        limit: int = 50,
        min_trades: int = 5
    ) -> List[TraderMetrics]:
        """Get top traders by alpha score."""
        return self.db.query(TraderMetrics).filter(
            TraderMetrics.time_period == time_period,
            TraderMetrics.total_trades >= min_trades
        ).order_by(TraderMetrics.alpha_score.desc()).limit(limit).all()

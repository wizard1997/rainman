"""FastAPI web server for Polymarket Tracker dashboard."""
import logging
from typing import List, Optional
from datetime import datetime, timedelta

from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from src.db.database import get_db, SessionLocal
from src.models import Trader, PositionSnapshot, Trade, TraderMetrics
from src.analysis.alpha_score import AlphaScoreCalculator

logger = logging.getLogger(__name__)

app = FastAPI(
    title="Polymarket Trader Tracker",
    description="Track and analyze top Polymarket traders",
    version="0.1.0"
)

# Mount static files
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/", response_class=HTMLResponse)
async def root():
    """Serve the main dashboard."""
    return HTMLResponse(content=get_dashboard_html())


@app.get("/api/traders")
async def get_traders(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    min_alpha: Optional[float] = None,
    db: Session = Depends(get_db)
):
    """Get list of tracked traders."""
    query = db.query(Trader).filter(Trader.is_tracked == True)
    
    if min_alpha:
        query = query.filter(Trader.alpha_score >= min_alpha)
    
    traders = query.order_by(Trader.alpha_score.desc()).offset(offset).limit(limit).all()
    
    return {
        "traders": [
            {
                "wallet_address": t.wallet_address,
                "username": t.username,
                "profile_image": t.profile_image_url,
                "twitter": t.twitter_username,
                "is_verified": t.is_verified,
                "alpha_score": t.alpha_score,
                "first_seen": t.first_seen_at.isoformat() if t.first_seen_at else None,
            }
            for t in traders
        ],
        "total": query.count()
    }


@app.get("/api/traders/{wallet_address}")
async def get_trader_detail(wallet_address: str, db: Session = Depends(get_db)):
    """Get detailed info for a specific trader."""
    trader = db.query(Trader).filter(
        Trader.wallet_address == wallet_address
    ).first()
    
    if not trader:
        raise HTTPException(status_code=404, detail="Trader not found")
    
    # Get latest positions
    latest_positions = db.query(PositionSnapshot).filter(
        PositionSnapshot.trader_id == wallet_address
    ).order_by(PositionSnapshot.snapshot_time.desc()).limit(20).all()
    
    # Get recent trades
    recent_trades = db.query(Trade).filter(
        Trade.trader_id == wallet_address
    ).order_by(Trade.entry_time.desc()).limit(20).all()
    
    # Get metrics
    metrics = db.query(TraderMetrics).filter(
        TraderMetrics.trader_id == wallet_address
    ).order_by(TraderMetrics.time_period).all()
    
    return {
        "wallet_address": trader.wallet_address,
        "username": trader.username,
        "profile_image": trader.profile_image_url,
        "bio": trader.bio,
        "twitter": trader.twitter_username,
        "is_verified": trader.is_verified,
        "alpha_score": trader.alpha_score,
        "first_seen": trader.first_seen_at.isoformat() if trader.first_seen_at else None,
        "positions": [
            {
                "market_id": p.market_id,
                "market_title": p.market_title,
                "outcome": p.outcome,
                "size": p.size,
                "avg_price": p.avg_price,
                "realized_pnl": p.realized_pnl,
                "unrealized_pnl": p.unrealized_pnl,
                "total_pnl": p.total_pnl,
                "snapshot_time": p.snapshot_time.isoformat() if p.snapshot_time else None
            }
            for p in latest_positions
        ],
        "recent_trades": [
            {
                "market_id": t.market_id,
                "market_title": t.market_title,
                "side": t.side.value if t.side else None,
                "outcome": t.outcome,
                "size": t.size,
                "entry_price": t.entry_price,
                "exit_price": t.exit_price,
                "realized_pnl": t.realized_pnl,
                "percent_return": t.percent_return,
                "entry_time": t.entry_time.isoformat() if t.entry_time else None,
                "exit_time": t.exit_time.isoformat() if t.exit_time else None,
                "status": t.status.value if t.status else None
            }
            for t in recent_trades
        ],
        "metrics": [
            {
                "time_period": m.time_period,
                "alpha_score": m.alpha_score,
                "alpha_rank": m.alpha_rank,
                "total_pnl": m.total_pnl,
                "win_rate": m.win_rate,
                "sharpe_ratio": m.sharpe_ratio,
                "max_drawdown": m.max_drawdown,
                "total_trades": m.total_trades
            }
            for m in metrics
        ]
    }


@app.get("/api/leaderboard")
async def get_leaderboard(
    period: str = Query("30d", regex="^(7d|30d|90d|all)$"),
    limit: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db)
):
    """Get leaderboard by alpha score."""
    calculator = AlphaScoreCalculator(db)
    top_traders = calculator.get_top_alpha_traders(
        time_period=period,
        limit=limit,
        min_trades=3
    )
    
    return {
        "period": period,
        "updated_at": datetime.utcnow().isoformat(),
        "traders": [
            {
                "rank": i + 1,
                "wallet_address": m.trader_id,
                "username": m.trader.username if m.trader else None,
                "profile_image": m.trader.profile_image_url if m.trader else None,
                "alpha_score": m.alpha_score,
                "total_pnl": m.total_pnl,
                "win_rate": m.win_rate,
                "total_trades": m.total_trades,
                "sharpe_ratio": m.sharpe_ratio
            }
            for i, m in enumerate(top_traders)
        ]
    }


@app.get("/api/stats")
async def get_stats(db: Session = Depends(get_db)):
    """Get overall statistics."""
    total_traders = db.query(Trader).filter(Trader.is_tracked == True).count()
    total_positions = db.query(PositionSnapshot).count()
    total_trades = db.query(Trade).count()
    
    # Get unique markets
    unique_markets = db.query(PositionSnapshot.market_id).distinct().count()
    
    # Get best trader
    best_trader = db.query(TraderMetrics).filter(
        TraderMetrics.time_period == "30d",
        TraderMetrics.alpha_rank == 1
    ).first()
    
    return {
        "total_traders_tracked": total_traders,
        "total_positions_snapshotted": total_positions,
        "total_trades_reconstructed": total_trades,
        "unique_markets": unique_markets,
        "best_trader_30d": {
            "wallet_address": best_trader.trader_id if best_trader else None,
            "username": best_trader.trader.username if best_trader and best_trader.trader else None,
            "alpha_score": best_trader.alpha_score if best_trader else None
        },
        "last_updated": datetime.utcnow().isoformat()
    }


def get_dashboard_html() -> str:
    """Return the dashboard HTML."""
    return '''
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Polymarket Trader Tracker</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }
        
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: #0f172a;
            color: #e2e8f0;
            line-height: 1.6;
        }
        
        .container {
            max-width: 1400px;
            margin: 0 auto;
            padding: 20px;
        }
        
        header {
            background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%);
            padding: 30px;
            border-radius: 12px;
            margin-bottom: 30px;
            border: 1px solid #334155;
        }
        
        h1 {
            font-size: 2.5rem;
            background: linear-gradient(135deg, #3b82f6, #8b5cf6);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            margin-bottom: 10px;
        }
        
        .subtitle {
            color: #94a3b8;
            font-size: 1.1rem;
        }
        
        .stats-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 20px;
            margin-bottom: 30px;
        }
        
        .stat-card {
            background: #1e293b;
            padding: 20px;
            border-radius: 12px;
            border: 1px solid #334155;
            transition: transform 0.2s, border-color 0.2s;
        }
        
        .stat-card:hover {
            transform: translateY(-2px);
            border-color: #3b82f6;
        }
        
        .stat-label {
            color: #94a3b8;
            font-size: 0.875rem;
            text-transform: uppercase;
            letter-spacing: 0.05em;
        }
        
        .stat-value {
            font-size: 2rem;
            font-weight: bold;
            color: #f8fafc;
            margin-top: 8px;
        }
        
        .section {
            background: #1e293b;
            border-radius: 12px;
            padding: 24px;
            margin-bottom: 30px;
            border: 1px solid #334155;
        }
        
        .section h2 {
            margin-bottom: 20px;
            color: #f8fafc;
            font-size: 1.5rem;
        }
        
        .tabs {
            display: flex;
            gap: 10px;
            margin-bottom: 20px;
        }
        
        .tab {
            padding: 8px 16px;
            border: 1px solid #334155;
            background: #0f172a;
            color: #94a3b8;
            border-radius: 6px;
            cursor: pointer;
            transition: all 0.2s;
        }
        
        .tab:hover, .tab.active {
            background: #3b82f6;
            color: white;
            border-color: #3b82f6;
        }
        
        table {
            width: 100%;
            border-collapse: collapse;
        }
        
        th {
            text-align: left;
            padding: 12px;
            color: #94a3b8;
            font-weight: 600;
            font-size: 0.875rem;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            border-bottom: 2px solid #334155;
        }
        
        td {
            padding: 16px 12px;
            border-bottom: 1px solid #334155;
        }
        
        tr:hover td {
            background: #252f47;
        }
        
        .rank {
            font-weight: bold;
            font-size: 1.25rem;
            color: #3b82f6;
        }
        
        .trader-name {
            font-weight: 600;
            color: #f8fafc;
        }
        
        .trader-address {
            font-size: 0.75rem;
            color: #64748b;
            font-family: monospace;
        }
        
        .alpha-score {
            font-weight: bold;
            font-size: 1.1rem;
        }
        
        .alpha-high { color: #10b981; }
        .alpha-mid { color: #f59e0b; }
        .alpha-low { color: #ef4444; }
        
        .pnl-positive { color: #10b981; }
        .pnl-negative { color: #ef4444; }
        
        .loading {
            text-align: center;
            padding: 40px;
            color: #94a3b8;
        }
        
        .error {
            background: #7f1d1d;
            color: #fecaca;
            padding: 16px;
            border-radius: 8px;
            margin: 20px 0;
        }
        
        .refresh-btn {
            background: #3b82f6;
            color: white;
            border: none;
            padding: 10px 20px;
            border-radius: 6px;
            cursor: pointer;
            font-size: 1rem;
            transition: background 0.2s;
        }
        
        .refresh-btn:hover {
            background: #2563eb;
        }
        
        .badge {
            display: inline-block;
            padding: 2px 8px;
            border-radius: 4px;
            font-size: 0.75rem;
            font-weight: 600;
            margin-left: 8px;
        }
        
        .badge-verified {
            background: #10b981;
            color: white;
        }
        
        footer {
            text-align: center;
            padding: 40px;
            color: #64748b;
            border-top: 1px solid #334155;
            margin-top: 40px;
        }
    </style>
</head>
<body>
    <div class="container">
        <header>
            <h1>🔮 Polymarket Trader Tracker</h1>
            <p class="subtitle">Discover and track the top prediction market traders</p>
        </header>
        
        <div class="stats-grid" id="stats">
            <div class="loading">Loading stats...</div>
        </div>
        
        <div class="section">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px;">
                <h2>🏆 Leaderboard</h2>
                <div class="tabs">
                    <button class="tab active" data-period="30d">30 Days</button>
                    <button class="tab" data-period="7d">7 Days</button>
                    <button class="tab" data-period="90d">90 Days</button>
                    <button class="tab" data-period="all">All Time</button>
                </div>
                <button class="refresh-btn" onclick="loadLeaderboard()">Refresh</button>
            </div>
            <div id="leaderboard">
                <div class="loading">Loading leaderboard...</div>
            </div>
        </div>
    </div>
    
    <footer>
        <p>Data sourced from Polymarket API • Built for tracking alpha</p>
    </footer>
    
    <script>
        let currentPeriod = '30d';
        
        // Load stats
        async function loadStats() {
            try {
                const response = await fetch('/api/stats');
                const data = await response.json();
                
                document.getElementById('stats').innerHTML = `
                    <div class="stat-card">
                        <div class="stat-label">Traders Tracked</div>
                        <div class="stat-value">${data.total_traders_tracked.toLocaleString()}</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-label">Positions</div>
                        <div class="stat-value">${data.total_positions_snapshotted.toLocaleString()}</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-label">Trades Reconstructed</div>
                        <div class="stat-value">${data.total_trades_reconstructed.toLocaleString()}</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-label">Markets</div>
                        <div class="stat-value">${data.unique_markets.toLocaleString()}</div>
                    </div>
                `;
            } catch (error) {
                console.error('Error loading stats:', error);
                document.getElementById('stats').innerHTML = '<div class="error">Failed to load stats</div>';
            }
        }
        
        // Load leaderboard
        async function loadLeaderboard(period = '30d') {
            currentPeriod = period;
            
            try {
                document.getElementById('leaderboard').innerHTML = '<div class="loading">Loading leaderboard...</div>';
                
                const response = await fetch(`/api/leaderboard?period=${period}&limit=50`);
                const data = await response.json();
                
                let html = '<table>';
                html += '<thead><tr>';
                html += '<th>Rank</th>';
                html += '<th>Trader</th>';
                html += '<th>Alpha Score</th>';
                html += '<th>P&L</th>';
                html += '<th>Win Rate</th>';
                html += '<th>Trades</th>';
                html += '<th>Sharpe</th>';
                html += '</tr></thead><tbody>';
                
                data.traders.forEach(trader => {
                    const alphaClass = trader.alpha_score >= 40 ? 'alpha-high' : 
                                      trader.alpha_score >= 20 ? 'alpha-mid' : 'alpha-low';
                    const pnlClass = trader.total_pnl >= 0 ? 'pnl-positive' : 'pnl-negative';
                    const pnlFormatted = '$' + (trader.total_pnl || 0).toLocaleString('en-US', {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2
                    });
                    const winRateFormatted = trader.win_rate ? (trader.win_rate * 100).toFixed(1) + '%' : 'N/A';
                    const sharpeFormatted = trader.sharpe_ratio ? trader.sharpe_ratio.toFixed(2) : 'N/A';
                    
                    html += '<tr>';
                    html += `<td class="rank">#${trader.rank}</td>`;
                    html += `<td>
                        <div class="trader-name">${trader.username || 'Anonymous'}
                            ${trader.is_verified ? '<span class="badge badge-verified">✓</span>' : ''}
                        </div>
                        <div class="trader-address">${trader.wallet_address.slice(0, 10)}...${trader.wallet_address.slice(-8)}</div>
                    </td>`;
                    html += `<td class="alpha-score ${alphaClass}">${trader.alpha_score ? trader.alpha_score.toFixed(1) : 'N/A'}</td>`;
                    html += `<td class="${pnlClass}">${pnlFormatted}</td>`;
                    html += `<td>${winRateFormatted}</td>`;
                    html += `<td>${trader.total_trades || 0}</td>`;
                    html += `<td>${sharpeFormatted}</td>`;
                    html += '</tr>';
                });
                
                html += '</tbody></table>';
                document.getElementById('leaderboard').innerHTML = html;
                
                // Update tab styles
                document.querySelectorAll('.tab').forEach(tab => {
                    tab.classList.toggle('active', tab.dataset.period === period);
                });
                
            } catch (error) {
                console.error('Error loading leaderboard:', error);
                document.getElementById('leaderboard').innerHTML = '<div class="error">Failed to load leaderboard</div>';
            }
        }
        
        // Tab click handlers
        document.querySelectorAll('.tab').forEach(tab => {
            tab.addEventListener('click', () => {
                loadLeaderboard(tab.dataset.period);
            });
        });
        
        // Initial load
        loadStats();
        loadLeaderboard();
        
        // Auto-refresh every 60 seconds
        setInterval(() => {
            loadStats();
            loadLeaderboard(currentPeriod);
        }, 60000);
    </script>
</body>
</html>
'''


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

#!/usr/bin/env python3
"""
Market Mapping Tool

Helps find overlapping markets between Polymarket and Kalshi.
Run this to populate the market_pairs table.
"""
import asyncio
import logging
from typing import List, Dict

import httpx
import click

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def fetch_polymarket_markets() -> List[Dict]:
    """Fetch active Polymarket markets."""
    url = "https://gamma-api.polymarket.com/markets"
    params = {
        "active": True,
        "closed": False,
        "archived": False,
        "limit": 100
    }
    
    async with httpx.AsyncClient() as client:
        response = await client.get(url, params=params)
        response.raise_for_status()
        return response.json()


async def fetch_kalshi_markets() -> List[Dict]:
    """Fetch active Kalshi markets."""
    url = "https://trading-api.kalshi.com/v1/markets"
    params = {
        "status": "active",
        "limit": 100
    }
    
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
            return data.get("markets", [])
        except Exception as e:
            logger.error(f"Error fetching Kalshi markets: {e}")
            return []


def find_potential_matches(pm_markets: List[Dict], kalshi_markets: List[Dict]) -> List[Dict]:
    """
    Find potential market matches based on title similarity.
    
    This is a simple keyword matching - in production you'd use
    more sophisticated NLP or manual curation.
    """
    matches = []
    
    # Keywords to match
    keywords = [
        "fed", "rate", "interest", "cpi", "inflation",
        "trump", "biden", "election", "president",
        "weather", "temperature", "rain", "snow",
        "super bowl", "world cup", "olympics",
        "bitcoin", "btc", "ethereum", "eth",
        "ukraine", "russia", "war", "putin",
        "oscar", "grammy", "emmy",
        "recession", "gdp", "unemployment"
    ]
    
    for pm in pm_markets:
        pm_title = pm.get("question", "").lower()
        pm_condition_id = pm.get("conditionId", "")
        
        for kalshi in kalshi_markets:
            kalshi_title = kalshi.get("title", "").lower()
            kalshi_ticker = kalshi.get("ticker", "")
            
            # Check for keyword matches
            for keyword in keywords:
                if keyword in pm_title and keyword in kalshi_title:
                    # Potential match
                    matches.append({
                        "pm_condition_id": pm_condition_id,
                        "pm_title": pm.get("question", ""),
                        "pm_category": pm.get("category", ""),
                        "kalshi_ticker": kalshi_ticker,
                        "kalshi_title": kalshi.get("title", ""),
                        "kalshi_category": kalshi.get("category", ""),
                        "matching_keyword": keyword,
                        "similarity_score": 0.5  # Placeholder
                    })
                    break
    
    return matches


@click.command()
@click.option('--save', is_flag=True, help='Save matches to database')
@click.option('--category', help='Filter by category (politics, economics, weather)')
def find_matches(save, category):
    """Find potential market matches between Polymarket and Kalshi."""
    
    async def run():
        click.echo("🔍 Fetching markets from Polymarket...")
        pm_markets = await fetch_polymarket_markets()
        click.echo(f"   Found {len(pm_markets)} Polymarket markets")
        
        click.echo("🔍 Fetching markets from Kalshi...")
        kalshi_markets = await fetch_kalshi_markets()
        click.echo(f"   Found {len(kalshi_markets)} Kalshi markets")
        
        click.echo("\n🤖 Finding potential matches...")
        matches = find_potential_matches(pm_markets, kalshi_markets)
        
        if category:
            matches = [m for m in matches if category.lower() in m.get("pm_category", "").lower()]
        
        click.echo(f"\n✅ Found {len(matches)} potential matches:\n")
        
        for i, match in enumerate(matches[:20], 1):  # Show top 20
            click.echo(f"{i}. {match['matching_keyword'].upper()}")
            click.echo(f"   Polymarket: {match['pm_title'][:80]}...")
            click.echo(f"   Kalshi:     {match['kalshi_title'][:80]}...")
            click.echo(f"   PM ID:      {match['pm_condition_id'][:30]}...")
            click.echo(f"   KS Ticker:  {match['kalshi_ticker']}")
            click.echo()
        
        if save and matches:
            from src.db.database import SessionLocal
            from src.models import MarketPair
            
            db = SessionLocal()
            try:
                added = 0
                for match in matches:
                    # Check if exists
                    existing = db.query(MarketPair).filter(
                        MarketPair.pm_condition_id == match["pm_condition_id"]
                    ).first()
                    
                    if not existing:
                        pair = MarketPair(
                            pm_condition_id=match["pm_condition_id"],
                            pm_market_title=match["pm_title"],
                            kalshi_ticker=match["kalshi_ticker"],
                            kalshi_market_title=match["kalshi_title"],
                            category=match.get("pm_category", ""),
                            is_active=True
                        )
                        db.add(pair)
                        added += 1
                
                db.commit()
                click.echo(f"💾 Saved {added} new market pairs to database")
                
            finally:
                db.close()
        
        click.echo("\n💡 Tip: Review these matches manually to confirm they're the same markets.")
        click.echo("   Then run with --save to store verified pairs.")
    
    asyncio.run(run())


@click.command()
def list_pairs():
    """List all mapped market pairs in database."""
    from src.db.database import SessionLocal
    from src.models import MarketPair
    
    db = SessionLocal()
    try:
        pairs = db.query(MarketPair).filter(MarketPair.is_active == True).all()
        
        click.echo(f"\n📊 Active Market Pairs: {len(pairs)}\n")
        
        for pair in pairs:
            click.echo(f"Category: {pair.category or 'Unknown'}")
            click.echo(f"  PM: {pair.pm_market_title[:70] if pair.pm_market_title else 'N/A'}...")
            click.echo(f"  KS: {pair.kalshi_market_title[:70] if pair.kalshi_market_title else 'N/A'}...")
            click.echo(f"  Correlation: {pair.correlation_score:.2f}")
            click.echo()
            
    finally:
        db.close()


cli = click.Group()
cli.add_command(find_matches)
cli.add_command(list_pairs)

if __name__ == "__main__":
    cli()

"""Application configuration."""
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings loaded from environment."""
    
    # Database
    database_url: str = "postgresql://polymarket:polymarket_dev@localhost:5432/polymarket_tracker"
    
    # Polymarket APIs
    polymarket_data_api_url: str = "https://data-api.polymarket.com"
    polymarket_gamma_api_url: str = "https://gamma-api.polymarket.com"
    polymarket_clob_api_url: str = "https://clob.polymarket.com"
    
    # App Settings
    log_level: str = "INFO"
    tracker_interval_seconds: int = 60
    leaderboard_update_interval_minutes: int = 5
    top_traders_count: int = 500
    
    # Feature Flags
    enable_real_time_alerts: bool = False
    
    # Kalshi API (optional)
    kalshi_api_key: str = ""
    kalshi_private_key_path: str = ""
    kalshi_use_demo: bool = False
    kalshi_read_only: bool = True
    
    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()

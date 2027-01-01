from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_name: str = "CryptoNinja Trading Engine"
    environment: str = "development"
    # This service is deliberately incapable of starting in a non-paper mode.
    paper_trading: Literal[True] = True

    @field_validator("paper_trading", mode="before")
    @classmethod
    def coerce_paper_trading(cls, value):
        if value in (True, "true", "True", "1", 1):
            return True
        return value
    # Review launch is a fixed £10 simulated bankroll, never customer money.
    starting_balance_gbp: float = Field(default=10, gt=0, le=10)
    max_trade_size_gbp: float = Field(default=1, gt=0, le=10)
    max_daily_loss_gbp: float = Field(default=1, gt=0, le=10)
    supabase_url: str = ""
    supabase_service_key: str = ""

    class Config:
        env_file = ".env"


settings = Settings()

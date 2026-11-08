from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "CryptoNinja Trading Engine"
    environment: str = "development"
    paper_trading: bool = True
    starting_balance_gbp: float = Field(default=10000, gt=0, allow_inf_nan=False)
    max_trade_size_gbp: float = Field(default=100, gt=0, allow_inf_nan=False)
    max_daily_loss_gbp: float = Field(default=250, gt=0, allow_inf_nan=False)
    supabase_url: str = ""
    supabase_service_key: str = ""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()

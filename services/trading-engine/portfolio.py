from auth import get_user_access_token
from config import settings
from market_data import get_price
from portfolio_service import PortfolioService, SupabaseTradeLoader


def _load_user_trades(user_id: str) -> list[dict]:
    return SupabaseTradeLoader(settings.supabase_url, settings.supabase_service_key, user_id, get_user_access_token(user_id))()


def get_portfolio_summary(user_id: str) -> dict:
    summary = PortfolioService(settings.starting_balance_gbp, lambda: _load_user_trades(user_id), get_price).get_summary()
    return {**summary, "user_id": user_id}

import { NextResponse } from "next/server";
import { createSupabaseServerClient } from "../../../lib/supabase-server";

export const dynamic = "force-dynamic";

export async function GET() {
  try {
    const supabase = await createSupabaseServerClient();
    const {
      data: { user },
      error: authError,
    } = await supabase.auth.getUser();

    if (authError || !user) {
      return NextResponse.json(
        { error: "Authentication is required." },
        { status: 401 },
      );
    }

    const { data, error } = await supabase
      .from("portfolio_history")
      .select("portfolio_value,cash,invested,unrealized_pnl,btc_price,created_at")
      .eq("user_id", user.id)
      .order("created_at", { ascending: false })
      .limit(1)
      .maybeSingle();

    if (error || !data) {
      return NextResponse.json({
        cash: 10,
        invested: 0,
        market_value: 0,
        portfolio_value: 10,
        unrealized_pnl: 0,
        return_percent: 0,
        btc_price: 0,
      });
    }

    const startingBalance = 10;
    const portfolioValue = Number(data.portfolio_value || 0);
    const invested = Number(data.invested || 0);
    const cash = Number(data.cash || 0);

    return NextResponse.json({
      cash,
      invested,
      market_value: Math.max(portfolioValue - cash, 0),
      portfolio_value: portfolioValue,
      unrealized_pnl: Number(data.unrealized_pnl || 0),
      return_percent: ((portfolioValue - startingBalance) / startingBalance) * 100,
      btc_price: Number(data.btc_price || 0),
      created_at: data.created_at,
    });
  } catch {
    return NextResponse.json(
      { error: "QA configuration is missing or not isolated." },
      { status: 503 },
    );
  }
}

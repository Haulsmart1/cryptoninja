import { NextResponse } from "next/server";
import { qaServiceRoleKey } from "../../../../lib/app-review.mjs";
import { qaIsolationError } from "../../../../lib/qa-isolation.mjs";
import { createQaAdminClient } from "../../../../lib/supabase-admin";
import { createSupabaseRouteClient } from "../../../../lib/supabase-route";

export const dynamic = "force-dynamic";

const headers = {
  "Cache-Control": "private, no-store",
};

export async function POST(request: Request) {
  const isolationError = qaIsolationError();
  if (isolationError) {
    return NextResponse.json({ error: isolationError }, { status: 503, headers });
  }

  const origin = request.headers.get("origin");
  const requestOrigin = new URL(request.url).origin;
  if (origin !== requestOrigin) {
    return NextResponse.json(
      { error: "Account deletion must come from this site." },
      { status: 403, headers },
    );
  }

  const supabase = await createSupabaseRouteClient();
  const {
    data: { user },
    error: userError,
  } = await supabase.auth.getUser();

  if (userError || !user) {
    return NextResponse.json(
      { error: "Sign in to delete this account." },
      { status: 401, headers },
    );
  }

  try {
    if (qaServiceRoleKey()) {
      const admin = createQaAdminClient();
      const { error: ledgerError } = await admin
        .from("paper_trade_logs")
        .delete()
        .eq("user_id", user.id);

      if (ledgerError) {
        return NextResponse.json(
          { error: "Unable to delete the paper ledger." },
          { status: 503, headers },
        );
      }

      const { error: deleteError } = await admin.auth.admin.deleteUser(user.id);
      if (deleteError) {
        return NextResponse.json(
          { error: "Unable to delete the auth user." },
          { status: 503, headers },
        );
      }
    } else {
      const { error: rpcError } = await supabase.rpc("delete_my_account");
      if (rpcError) {
        return NextResponse.json(
          { error: "Unable to delete this account." },
          { status: 503, headers },
        );
      }
    }

    await supabase.auth.signOut({ scope: "local" });
    return NextResponse.json({ deleted: true }, { headers });
  } catch {
    return NextResponse.json(
      { error: "Account deletion is unavailable." },
      { status: 503, headers },
    );
  }
}

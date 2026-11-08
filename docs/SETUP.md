# Setup Guide

Use Node 20+ and Python 3.12. The current frontend is Next.js 15.5.28.

Copy the example environment files locally and fill values through your local or
hosting secret configuration. The web uses the public Supabase project URL/key;
the engine's Supabase service credential remains server-only. Keep paper mode and
existing risk limits enabled. Never put a service credential in a NEXT_PUBLIC_
variable.

See [the dashboard repair and release guide](dashboard-repair.md) for complete
validation commands, required Supabase ownership/RLS policies, existing-schema
checks and deployment instructions. Do not blindly replay the historical schemas
against an existing project: 0001 and 001 overlap.

Start the engine from `services/trading-engine`:

```bash
.venv/bin/uvicorn main:app --reload --port 8000
```

Start the frontend from `apps/web`:

```bash
npm ci
npm run dev
```

Configure TRADING_ENGINE_URL to point to that engine. Sign in through Supabase,
then use the dashboard's Run Paper Trade button to evaluate a paper signal. The
engine verifies the user, risk limits and cash; a HOLD is a valid no-trade result.
The old unauthenticated `/paper/order` demo endpoint is no longer available.

Stripe remains a placeholder; it is not required for paper dashboard validation.

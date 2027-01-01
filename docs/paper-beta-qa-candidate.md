# Paper-trading beta QA candidate

Draft candidate stacked on PR #21. Paper only. Not a production release.

## Isolated services

- Supabase test project: `runttiathywsxocuzwow`
- Production Supabase project `ksfwqanjkxuxfuusodko` is refused
- Production engine `cryptoninja-o0cg.onrender.com` is refused
- Missing QA configuration fails closed

## QA web environment variable names

- `NEXT_PUBLIC_SUPABASE_URL`
- `NEXT_PUBLIC_SUPABASE_ANON_KEY`
- `TRADING_ENGINE_URL`
- `NEXT_PUBLIC_SITE_URL`
- `SUPABASE_SERVICE_ROLE_KEY` (optional server-only fallback for account deletion)
- `APP_REVIEW_EMAIL` (reviewer password sign-in)

## QA engine environment variable names

- `SUPABASE_URL`
- `SUPABASE_SERVICE_KEY`
- `PAPER_TRADING`
- `STARTING_BALANCE_GBP`
- `MAX_TRADE_SIZE_GBP`
- `MAX_DAILY_LOSS_GBP`
- `ENVIRONMENT`
- `APP_NAME`

Do not set `COINBASE_API_KEY`, `COINBASE_API_SECRET`, `EXCHANGE_CREDENTIALS_KEY`, `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, or `SQUARE_ACCESS_TOKEN`.

## Supabase Auth redirect paths

Allow these paths on the QA web origin:

- `/auth/confirm`
- `/auth/callback`
- `/auth/callback?next=/dashboard`
- `/auth/callback?next=/reset-password`
- `/login`
- `/register`
- `/forgot-password`
- `/reset-password`
- `/dashboard`
- `/privacy`
- `/support`
- `/account`

Human email confirmation remains a GET of `/auth/confirm` plus an explicit same-origin POST. Scanner GET must not redeem the token.

## Schema

The candidate uses the existing `paper_trade_logs` ledger (`user_id`, `engine_trade_id`, fill fields, `cash_gbp`). Account deletion without a service role key needs `supabase/migrations/007_delete_my_account.sql` on the isolated test project only.

## App review

Public pages: `/privacy` and `/support`.

The paper-beta preview origin is:

`https://cryptoninja-git-cursor-paper-trading-be-a690ee-wizards-42eec65e.vercel.app`

Allow these exact Supabase Auth redirect URLs on `runttiathywsxocuzwow`:

- `https://cryptoninja-git-cursor-paper-trading-be-a690ee-wizards-42eec65e.vercel.app/auth/confirm`
- `https://cryptoninja-git-cursor-paper-trading-be-a690ee-wizards-42eec65e.vercel.app/auth/callback`
- `https://cryptoninja-git-cursor-paper-trading-be-a690ee-wizards-42eec65e.vercel.app/auth/callback?next=/dashboard`
- `https://cryptoninja-git-cursor-paper-trading-be-a690ee-wizards-42eec65e.vercel.app/auth/callback?next=/reset-password`
- `https://cryptoninja-git-cursor-paper-trading-be-a690ee-wizards-42eec65e.vercel.app/login`
- `https://cryptoninja-git-cursor-paper-trading-be-a690ee-wizards-42eec65e.vercel.app/register`
- `https://cryptoninja-git-cursor-paper-trading-be-a690ee-wizards-42eec65e.vercel.app/forgot-password`
- `https://cryptoninja-git-cursor-paper-trading-be-a690ee-wizards-42eec65e.vercel.app/reset-password`
- `https://cryptoninja-git-cursor-paper-trading-be-a690ee-wizards-42eec65e.vercel.app/dashboard`
- `https://cryptoninja-git-cursor-paper-trading-be-a690ee-wizards-42eec65e.vercel.app/account`
- `https://cryptoninja-git-cursor-paper-trading-be-a690ee-wizards-42eec65e.vercel.app/privacy`
- `https://cryptoninja-git-cursor-paper-trading-be-a690ee-wizards-42eec65e.vercel.app/support`

The connected iOS and Android apps load that same HTTPS origin, so they use the same redirect URLs. Do not add production hosts.

Seed the reviewer user without committing a password:

```sh
SUPABASE_URL=https://runttiathywsxocuzwow.supabase.co \
SUPABASE_SERVICE_ROLE_KEY=... \
APP_REVIEW_EMAIL=... \
APP_REVIEW_PASSWORD=... \
node scripts/seed-app-review-user.mjs
```

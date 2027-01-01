-- Paper-beta only. Apply to isolated test project runttiathywsxocuzwow.
-- Do not apply to production project ksfwqanjkxuxfuusodko.

create or replace function public.delete_my_account()
returns void
language plpgsql
security definer
set search_path = public, auth
as $$
declare
  caller uuid := auth.uid();
begin
  if caller is null then
    raise exception 'Sign in to delete this account.';
  end if;

  delete from public.paper_trade_logs
  where user_id = caller;

  delete from public.portfolio_history
  where user_id = caller;

  delete from public.ai_signals
  where user_id = caller;

  delete from public.ai_memories
  where user_id = caller;

  delete from public.audit_logs
  where user_id = caller;

  delete from public.profiles
  where id = caller;

  delete from auth.users
  where id = caller;
end;
$$;

revoke all on function public.delete_my_account() from public;
revoke all on function public.delete_my_account() from anon;
grant execute on function public.delete_my_account() to authenticated;

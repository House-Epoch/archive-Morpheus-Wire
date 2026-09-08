CREATE OR REPLACE FUNCTION public.compute_screenwire_token_cost()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
declare
    rate record;
    uncached_tokens    numeric;
    cached_billable    numeric;
    non_reason_tokens  numeric;
    input_cost         numeric(12,6);
    output_cost        numeric(12,6);
    reasoning_cost     numeric(12,6);
    cached_cost        numeric(12,6);
    per_call_cost      numeric(12,6);
    in_rate            numeric := 0;
    out_rate           numeric := 0;
    reason_rate        numeric := 0;
    cached_rate        numeric := 0;
    call_rate          numeric := 0;
begin
    select *
      into rate
      from public.morpheuswire_model_pricing
     where provider = new.provider
       and model = new.model
       and effective_at <= coalesce(new.created_at, timezone('utc', now()))
     order by effective_at desc
     limit 1;

    if found then
        in_rate     := coalesce(rate.input_per_1m_usd, 0);
        out_rate    := coalesce(rate.output_per_1m_usd, 0);
        reason_rate := coalesce(rate.reasoning_per_1m_usd, 0);
        cached_rate := coalesce(rate.cached_input_per_1m_usd, 0);
        call_rate   := coalesce(rate.per_call_usd, 0);
    end if;

    if coalesce(new.input_tokens, 0) > 0 then
        cached_billable := least(coalesce(new.cached_input_tokens, 0), new.input_tokens);
        uncached_tokens := new.input_tokens - cached_billable;
    else
        cached_billable := coalesce(new.cached_input_tokens, 0);
        uncached_tokens := 0;
    end if;

    -- OpenAI cache-write tokens are a subset of uncached input. Preserve all
    -- existing component/estimate override behavior and historical rows.
    if new.provider = 'openai' and new.model in ('gpt-6-astra', 'gpt-5.6-sol') then
        if greatest(coalesce(new.input_tokens, 0), coalesce(new.cached_input_tokens, 0)) > 272000 then
            in_rate := in_rate * 2;
            cached_rate := cached_rate * 2;
            out_rate := out_rate * 1.5;
            reason_rate := reason_rate * 1.5;
        end if;
    end if;
    input_cost := uncached_tokens * in_rate / 1000000.0;
    if new.provider = 'openai' and new.model in ('gpt-6-astra', 'gpt-5.6-sol')
       and coalesce(new.metadata->>'cache_write_tokens', '') ~ '^[0-9]+$' then
        input_cost := (uncached_tokens + least(
            (new.metadata->>'cache_write_tokens')::numeric, uncached_tokens) * 0.25)
            * in_rate / 1000000.0;
    end if;
    cached_cost := cached_billable * cached_rate / 1000000.0;

    if coalesce(new.reasoning_tokens, 0) > 0
       and coalesce(new.reasoning_tokens, 0) <= coalesce(new.output_tokens, 0) then
        non_reason_tokens := new.output_tokens - new.reasoning_tokens;
        output_cost    := non_reason_tokens * out_rate / 1000000.0;
        reasoning_cost := new.reasoning_tokens * reason_rate / 1000000.0;
    else
        output_cost    := coalesce(new.output_tokens, 0) * out_rate / 1000000.0;
        reasoning_cost := coalesce(new.reasoning_tokens, 0) * reason_rate / 1000000.0;
    end if;

    per_call_cost := call_rate;

    if coalesce(new.input_cost_usd, 0) = 0 then
        new.input_cost_usd := input_cost;
    end if;
    if coalesce(new.output_cost_usd, 0) = 0 then
        new.output_cost_usd := output_cost;
    end if;
    if coalesce(new.reasoning_cost_usd, 0) = 0 then
        new.reasoning_cost_usd := reasoning_cost;
    end if;
    if coalesce(new.cached_input_cost_usd, 0) = 0 then
        new.cached_input_cost_usd := cached_cost;
    end if;
    if coalesce(new.per_call_cost_usd, 0) = 0 then
        new.per_call_cost_usd := per_call_cost;
    end if;

    if coalesce(new.estimated_cost_usd, 0) = 0 then
        new.estimated_cost_usd :=
            coalesce(new.input_cost_usd, 0)
            + coalesce(new.output_cost_usd, 0)
            + coalesce(new.reasoning_cost_usd, 0)
            + coalesce(new.cached_input_cost_usd, 0)
            + coalesce(new.per_call_cost_usd, 0);
    end if;

    return new;
end;
$function$

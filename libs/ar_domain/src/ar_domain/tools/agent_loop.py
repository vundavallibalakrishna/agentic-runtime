"""Plan, act, check and retry. Spec: docs/03-specs/07-agent-runtime.md.

The model owns the turn: it sees tool results, a failed call is sent back for
another attempt, and every step is traced.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from typing import TYPE_CHECKING

from ar_common.offload import run_sync
from ar_common.time import utcnow
from ar_common.wrapping import wrap_tool_result
from ar_domain.models.streaming import Coalescer, listening
from ar_domain.orchestration.spend import charge, pool_limit
from ar_domain.runs.failure import fail_run
from ar_domain.runs.logic import DEFAULT_RUN_BUDGET, budget_exceeded
from ar_domain.runs.request import asked, permissions_of
from ar_domain.tools.gateway_client import execute_tool
from ar_domain.tools.images import build_image_message, collect_images
from ar_domain.tools.logic import call_args_hash
from ar_domain.tools.pipeline import ToolPipeline

if TYPE_CHECKING:
    from typing import Any


def model_alias_for(store: Any, run: dict[str, object]) -> str:
    """Conversation choice, then the agent alias, then reasoning."""
    conversation = store.conversations.get(run.get("conversation_id"))
    if isinstance(conversation, dict):
        chosen = conversation.get("model_alias")
        if isinstance(chosen, str) and chosen.strip():
            return chosen.strip()
    version = store.versions.get(run.get("agent_version_id"))
    definition = version.get("definition") if isinstance(version, dict) else None
    model = definition.get("model") if isinstance(definition, dict) else None
    if isinstance(model, dict):
        alias = model.get("alias")
        if isinstance(alias, str) and alias.strip():
            return alias.strip()
    return "reasoning"


def read_budget(
    definition: dict[str, object], run: dict[str, object] | None = None
) -> dict[str, int]:
    """Customer limits, with the platform defaults for anything omitted.

    The agent's budget is the base. A routine's own budget is a ceiling under it: a run a
    routine started gets the lower of the two for each limit, so a routine can be held
    tighter than its agent and can never be given more.
    """
    raw = definition.get("budget")
    source = raw if isinstance(raw, dict) else {}
    defaults = dict(DEFAULT_RUN_BUDGET)
    limits: dict[str, int] = {}
    for key, default in defaults.items():
        value = source.get(key, default)
        if isinstance(value, bool) or not isinstance(value, int):
            limits[key] = default
        else:
            limits[key] = value
    override = run.get("budget_override") if isinstance(run, dict) else None
    if override is None and isinstance(run, dict):
        # A called agent loaded from the database has its budget on its request.
        override = asked(run, "budget")
    if isinstance(override, dict):
        for key, value in override.items():
            if key in limits and isinstance(value, int) and not isinstance(value, bool):
                limits[key] = min(limits[key], value)
    if isinstance(run, dict) and run.get("trigger") == "routine":
        _apply_ceiling(limits, run.get("budget"))
    return limits


def _apply_ceiling(limits: dict[str, int], ceiling: object) -> None:
    """Lower each limit to the routine's. A cost of 0 on a routine sets no cost ceiling."""
    if not isinstance(ceiling, dict):
        return
    for key, value in ceiling.items():
        if key not in limits or isinstance(value, bool) or not isinstance(value, int):
            continue
        if key == "max_cost_micros" and value == 0:
            continue
        limits[key] = min(limits[key], value)


async def run_agent_loop(  # noqa: PLR0911, PLR0912, PLR0915
    store: Any,
    run: dict[str, object],
    assistant: dict[str, object],
    user_text: str,
    *,
    one_step: bool = False,
) -> bool:
    """Run the model loop. Return false when the agent has no tools and makes one model call."""
    definition = _definition(store, run)
    if definition is None:
        return False
    limits = read_budget(definition, run)
    if limits["max_tool_calls"] <= 0 and not asked(run, "orchestration_child"):
        return False
    alias = model_alias_for(store, run)
    if store._completion_call(uuid.UUID(str(run["tenant_id"])), alias) is None:
        # No model is connected to the alias. The turn says so; nothing answers in its place.
        _stop_error(
            store,
            run,
            assistant,
            f"The model alias '{alias}' is not connected to a registered model. "
            "Open Models and point the alias at a provider.",
            code="model_unavailable",
        )
        return True
    version_id = run.get("agent_version_id")
    user_id = run.get("user_id")
    if not isinstance(version_id, uuid.UUID) or not isinstance(user_id, uuid.UUID):
        return False
    catalog = ToolPipeline(store).resolve_catalog(agent_version_id=version_id, user_id=user_id)
    raw_tools = catalog.get("tools")
    tools = (
        [row for row in raw_tools if isinstance(row, dict)] if isinstance(raw_tools, list) else []
    )
    from ar_domain.orchestration.engine import (  # noqa: PLC0415
        ORCHESTRATION_NAMES,
        orchestration_tools,
        restore_checkpoint,
        save_checkpoint,
    )
    from ar_domain.workspace.turn import opening_messages  # noqa: PLC0415

    extra_tools, extra_index = orchestration_tools(store, run, definition)
    # An agent with no tools takes this loop too: one way to ask the model, so its answer is
    # written as it arrives, sees the conversation so far and can be stopped and continued.
    by_name = _index(tools)
    by_name.update(extra_index)
    # The model chooses a skill: when the agent has skills, offer skills.load so it can
    # load the one the prompt lists, whether or not the agent binds the skills server.
    if definition.get("skills") and "skills.load" not in by_name:
        load_row = _catalogue_row(store, "skills.load", "skills__load")
        if load_row is not None:
            tools = [*tools, load_row]
            by_name["skills__load"] = load_row
            by_name["skills.load"] = load_row
    from ar_domain.documents.binding import turn_has_documents  # noqa: PLC0415
    from ar_domain.documents.sections import carry_outputs  # noqa: PLC0415

    carry_outputs(store, run)
    documents_turn = turn_has_documents(
        store, run, definition if isinstance(definition, dict) else None
    )
    if documents_turn:
        tools, by_name = _offer_document_tools(store, tools, by_name, definition)
    openai_tools = [_openai_tool(row) for row in tools]
    openai_tools.extend(extra_tools)
    # Above the threshold, offer the core tools, the tools closest to what the person asked
    # and the search tool; the full catalogue stays in by_name so a searched tool resolves,
    # and its schema joins the next call.
    deferred = bool(catalog.get("tool_search_active"))
    offered: set[str] = {_spec_name(spec) for spec in openai_tools}
    if deferred:
        core = [row for row in tools if str(row.get("qualified_name")) in _CORE_WHEN_SEARCHING]
        core.extend(_closest(store, version_id, user_id, user_text, core))
        if not any(str(row.get("qualified_name")) == "session.search" for row in core):
            search_row = _search_tool_row(store)
            if search_row is not None:
                core.append(search_row)
                by_name[str(search_row["model_name"])] = search_row
                by_name[str(search_row["qualified_name"])] = search_row
        openai_tools = [_openai_tool(row) for row in core]
        openai_tools.extend(extra_tools)
        offered = {_spec_name(spec) for spec in openai_tools}
    from ar_common.logging import get_logger  # noqa: PLC0415

    # Tool names are not content. This is how a turn's choice of tool is explained later.
    get_logger(__name__).info("tools_offered", run_id=str(run.get("id")), names=sorted(offered))
    from ar_domain.tools.structured import schema_for  # noqa: PLC0415

    schema = schema_for(definition, asked(run, "response_format"))
    from ar_domain.tools.worker_loop import (  # noqa: PLC0415
        apply_worker_loop,
        consume_one_tool,
        read_worker_loop,
        snapshot,
        write_worker_loop,
    )

    saved_loop = read_worker_loop(run)
    resumed_loop = (
        apply_worker_loop(saved_loop)
        if isinstance(saved_loop, dict) and isinstance(saved_loop.get("messages"), list)
        else None
    )
    restored = None if resumed_loop is not None else restore_checkpoint(run)
    messages: list[dict[str, object]]
    previews: list[dict[str, object]]
    if resumed_loop is not None:
        messages = resumed_loop["messages"]
        steps = resumed_loop["steps"]
        used_calls = resumed_loop["used_calls"]
        tokens = resumed_loop["tokens"]
        tokens_in_total = resumed_loop["tokens_in_total"]
        tokens_out_total = resumed_loop["tokens_out_total"]
        prompt_seen = resumed_loop["prompt_seen"]
        cost = resumed_loop["cost"]
        previews = resumed_loop["previews"]
        user_text = str(resumed_loop["user_text"] or user_text)
        started = resumed_loop["started"]
        repairs = resumed_loop["repairs"]
        consecutive_errors = resumed_loop["consecutive_errors"]
        planned = resumed_loop["planned"]
        failed_open = resumed_loop["failed_open"]
        usage_source = str(resumed_loop.get("usage_source") or "")
    elif restored is None:
        if not str(run.get("agent_settings") or ""):
            from ar_domain.config_docs.book import agent_settings_block  # noqa: PLC0415

            run["agent_settings"] = agent_settings_block(store, run)
        messages = opening_messages(run, definition, user_text)
        steps = 0
        used_calls = 0
        tokens = 0
        tokens_in_total = 0
        tokens_out_total = 0
        prompt_seen = 0
        cost = 0
        previews = []
        started = time.monotonic()
        repairs = 0
        consecutive_errors = 0
        planned = False
        failed_open = False
        usage_source = ""
    else:
        messages = restored["messages"]
        steps = restored["steps"]
        used_calls = restored["used_calls"]
        tokens = restored["tokens"]
        tokens_in_total = restored["tokens_in"]
        tokens_out_total = restored["tokens_out"]
        prompt_seen = 0
        cost = restored["cost"]
        previews = restored["previews"]
        user_text = str(restored["user_text"] or user_text)
        started = time.monotonic() - restored["elapsed_s"]
        repairs = 0
        consecutive_errors = 0
        planned = False
        failed_open = False
        usage_source = ""
    provider_retries = 0
    from ar_domain.loop.planning import planning_enabled  # noqa: PLC0415
    from ar_domain.loop.repair import output_repair_limit, tool_failure_limit  # noqa: PLC0415

    repair_cap = output_repair_limit(definition)
    _tell_schema(messages, schema)
    failure_cap = tool_failure_limit(definition)
    deltas = _deltas(store, run, assistant)
    while True:
        if isinstance(saved_loop, dict) and saved_loop.get("phase") == "tools":
            kind = await consume_one_tool(
                store,
                run,
                assistant,
                saved_loop,
                by_name=by_name,
                limits=limits,
                alias=alias,
                deferred=deferred,
                openai_tools=openai_tools,
                offered=offered,
                stepped=one_step,
            )
            write_worker_loop(run, saved_loop)
            applied = apply_worker_loop(saved_loop)
            messages = applied["messages"]
            steps = applied["steps"]
            used_calls = applied["used_calls"]
            tokens = applied["tokens"]
            tokens_in_total = applied["tokens_in_total"]
            tokens_out_total = applied["tokens_out_total"]
            prompt_seen = applied["prompt_seen"]
            cost = applied["cost"]
            previews = applied["previews"]
            consecutive_errors = applied["consecutive_errors"]
            failed_open = applied["failed_open"]
            started = applied["started"]
            repairs = applied["repairs"]
            usage_source = str(applied["usage_source"] or usage_source)
            run["step_kind"] = kind
            saved_loop = read_worker_loop(run)
            if kind == "sections" and not one_step:
                from ar_domain.documents.sections import run_pending  # noqa: PLC0415

                run_pending(store, run)
                continue
            if one_step or kind in {"paused", "final", "sections", "agents"}:
                return True
            if kind == "tools":
                continue
        steps += 1
        # An agent called by another also stops when the pool it shares with the others
        # in that call is empty.
        limit = _over(limits, steps, tokens, cost, started, used_calls) or pool_limit(run, store)
        if limit is not None:
            # What was spent before the stop still counts.
            _remember_usage(
                run, tokens_in_total, tokens_out_total, cost, steps - 1, usage_source=usage_source
            )
            _stop_budget(store, run, assistant, limit, previews)
            return True
        if planning_enabled(definition, documents=documents_turn) and (
            not planned or run.get("needs_replan")
        ):
            planned = await _take_plan(
                store,
                run,
                messages,
                alias,
                repairing=bool(run.get("needs_replan")),
                limits=limits,
                started=started,
            )
            run["needs_replan"] = False
        messages = _fit_context(store, run, messages, limits, definition)
        _offer_retrieve(store, run, by_name, openai_tools, offered)
        if _remaining(limits, started) <= 0:
            _remember_usage(
                run, tokens_in_total, tokens_out_total, cost, steps - 1, usage_source=usage_source
            )
            _stop_budget(store, run, assistant, "max_wall_clock_s", previews)
            return True
        if deltas.sent:
            # An earlier round wrote text and then called a tool or was asked again. The
            # reader's copy of the message starts over with this round.
            _restart_message(store, run, assistant, alias)
            deltas = _deltas(store, run, assistant)
        try:
            with listening(deltas.feed):
                turn = await _ask(
                    store,
                    messages,
                    [] if run.get("tools_closed") else openai_tools,
                    run=run,
                    alias=alias,
                    limits=limits,
                    started=started,
                    definition=definition,
                    response_format=schema,
                )
        except asyncio.CancelledError:
            # Stopped while the model was writing: the reader keeps what was on the screen.
            deltas.flush()
            _keep_written(assistant, "".join(deltas.written))
            raise
        deltas.flush()
        if isinstance(turn, dict):
            _note_endpoint(store, run, turn, steps)
            _emit_reasoning(store, run, assistant, definition, turn)
        if isinstance(turn, dict) and turn.get("parse_error"):
            if repairs < repair_cap:
                repairs += 1
                messages.append(
                    {
                        "role": "user",
                        "content": _repair_text("parse", str(turn.get("parse_error"))),
                    }
                )
                _audit(
                    store,
                    run,
                    "run.retried",
                    str(run.get("id")),
                    {"reason": "parse"},
                    outcome="failure",
                )
                _emit_repair(store, run, "parse")
                continue
            _stop_error(store, run, assistant, _terminal_text(), code="repair_exhausted")
            return True
        if isinstance(turn, dict) and turn.get("context_length_exceeded"):
            if repairs < repair_cap:
                repairs += 1
                messages = _fit_context(store, run, messages, limits, definition, force=True)
                _audit(
                    store,
                    run,
                    "run.retried",
                    str(run.get("id")),
                    {"reason": "context_length"},
                    outcome="failure",
                )
                _emit_repair(store, run, "context_length")
                continue
            _remember_usage(
                run, tokens_in_total, tokens_out_total, cost, steps, usage_source=usage_source
            )
            _stop_error(
                store,
                run,
                assistant,
                "This conversation is too long for the model. Start a new one.",
                code="context_length_exceeded",
            )
            return True
        if isinstance(turn, dict) and turn.get("budget_exhausted"):
            _remember_usage(
                run, tokens_in_total, tokens_out_total, cost, steps, usage_source=usage_source
            )
            _stop_budget(store, run, assistant, "max_wall_clock_s", previews)
            return True
        if not isinstance(turn, dict) or _provider_error(turn):
            if provider_retries < 2:
                provider_retries += 1
                await asyncio.sleep(0.2 * provider_retries)
                _audit(
                    store,
                    run,
                    "run.retried",
                    str(run.get("id")),
                    {"reason": "provider"},
                    outcome="failure",
                )
                _emit_repair(store, run, "provider")
                continue
            _remember_usage(
                run, tokens_in_total, tokens_out_total, cost, steps, usage_source=usage_source
            )
            _stop_error(store, run, assistant, "The model provider did not answer.")
            return True
        provider_retries = 0
        raw_usage = turn.get("usage")
        usage = raw_usage if isinstance(raw_usage, dict) else {}
        if "usage_source" in usage:
            step_source = str(usage.get("usage_source") or "unknown")
        elif "tokens_in" in usage or "tokens_out" in usage:
            # A test double or an older caller that already counted tokens.
            step_source = "provider"
        else:
            step_source = "unknown"
        if step_source == "provider":
            step_in = _whole(usage.get("tokens_in"))
            step_out = _whole(usage.get("tokens_out"))
        else:
            step_in, step_out = _estimate_step(messages, turn)
            step_source = "estimated"
            store._emit(
                run,
                "warning",
                {
                    "code": "usage_estimated",
                    "message": (
                        "The provider omitted token usage. "
                        "Counts on this step are estimates and are not billed."
                    ),
                    "tokens_in": step_in,
                    "tokens_out": step_out,
                },
            )
        # The provider reports the whole prompt every call. Usage and cost keep
        # that full count. The budget adds only the growth since the previous
        # prompt, plus this step's output.
        before = tokens
        tokens, prompt_seen = _charge_budget(tokens, prompt_seen, step_in, step_out)
        step_budget_tokens = tokens - before
        tokens_in_total += step_in
        tokens_out_total += step_out
        served = turn.get("model_id")
        if step_source == "provider":
            step_cost, priced = price_step(store, run, alias, step_in, step_out)
        else:
            step_cost, priced = 0, None
        model_id = str(served) if served else priced
        cost += step_cost
        charge(run, step_budget_tokens, step_cost, tokens_in=step_in, tokens_out=step_out)
        usage_source = _merge_source(usage_source, step_source)
        if step_source == "provider":
            note_model_usage(
                store, run, alias, model_id, step=steps, tokens_in=step_in, tokens_out=step_out
            )
        calls = turn.get("tool_calls")
        if not isinstance(calls, list) or not calls:
            answer = str(turn.get("text") or "").strip()
            if not answer:
                if repairs < repair_cap:
                    repairs += 1
                    messages.append({"role": "assistant", "content": ""})
                    messages.append({"role": "user", "content": _repair_text("empty", "")})
                    _audit(
                        store,
                        run,
                        "run.retried",
                        str(run.get("id")),
                        {"reason": "empty"},
                        outcome="failure",
                    )
                    _emit_repair(store, run, "empty")
                    continue
                answer = "The model returned an empty answer."
            if schema:
                from ar_domain.tools.structured import accept_output  # noqa: PLC0415

                canonical, problem = accept_output(answer, schema)
                if canonical is not None:
                    answer = canonical
                if problem and repairs >= repair_cap:
                    # The caller asked for an object in this schema. Text that is not one
                    # is not an answer, so it is not stored as one.
                    _remember_usage(
                        run,
                        tokens_in_total,
                        tokens_out_total,
                        cost,
                        steps,
                        usage_source=usage_source,
                    )
                    _stop_error(
                        store,
                        run,
                        assistant,
                        f"The answer did not match the required JSON schema ({problem}).",
                        code="repair_exhausted",
                    )
                    return True
                if problem:
                    repairs += 1
                    messages.append({"role": "assistant", "content": answer})
                    messages.append({"role": "user", "content": _schema_retry(problem, schema)})
                    _audit(
                        store,
                        run,
                        "run.retried",
                        str(run.get("id")),
                        {"reason": "structured_output"},
                        outcome="failure",
                    )
                    _emit_repair(store, run, "structured_output")
                    continue
            answer = _checked(store, run, answer, failed_open=failed_open, tool_calls=used_calls)
            _remember_usage(
                run, tokens_in_total, tokens_out_total, cost, steps, usage_source=usage_source
            )
            followups = await _followups(store, run, definition, user_text, answer)
            _finish(store, run, assistant, answer, previews, followups=followups)
            return True
        if not planned:
            _plan(store, run, calls)
            planned = True
        messages.append({"role": "assistant", "content": None, "tool_calls": _wire_calls(calls)})
        if one_step:
            write_worker_loop(
                run,
                snapshot(
                    messages=messages,
                    steps=steps,
                    used_calls=used_calls,
                    tokens=tokens,
                    tokens_in=tokens_in_total,
                    tokens_out=tokens_out_total,
                    prompt_seen=prompt_seen,
                    cost=cost,
                    previews=previews,
                    elapsed_s=time.monotonic() - started,
                    user_text=user_text,
                    repairs=repairs,
                    consecutive_errors=consecutive_errors,
                    planned=planned,
                    failed_open=failed_open,
                    phase="tools",
                    pending_calls=calls,
                    usage_source=usage_source,
                ),
            )
            run["step_kind"] = "tools"
            return True
        batch_images: list[dict[str, object]] = []
        ran_together: set[int] = set()
        for position, call in enumerate(calls):
            if position in ran_together or not isinstance(call, dict):
                continue
            if used_calls >= limits["max_tool_calls"] and not run.get("tools_closed"):
                # The agent wants more tools than it may use. It answers from what it found.
                close_tools(run, messages, calls[position:])
                break
            if used_calls >= limits["max_tool_calls"]:
                # It asked for a tool again with none offered. What was spent still counts.
                _remember_usage(
                    run, tokens_in_total, tokens_out_total, cost, steps, usage_source=usage_source
                )
                _stop_budget(store, run, assistant, "max_tool_calls", previews)
                return True
            used_calls += 1
            name = str(call.get("name") or "")
            if name in ORCHESTRATION_NAMES:
                from ar_domain.orchestration.engine import handle_orchestration  # noqa: PLC0415

                state = {
                    "messages": messages,
                    "steps": steps,
                    "tokens": tokens,
                    "tokens_in": tokens_in_total,
                    "tokens_out": tokens_out_total,
                    "cost": cost,
                    "used_calls": used_calls,
                    "previews": previews,
                    "started": started,
                    "user_text": user_text,
                    "limits": limits,
                }
                outcome = await handle_orchestration(store, run, assistant, call, state)
                if outcome is None:
                    save_checkpoint(run, state, str(call.get("id") or "ask"))
                    await _flush_run(store)
                    return True
                added_tokens = outcome.get("tokens")
                added_cost = outcome.get("cost")
                if isinstance(added_tokens, int) and not isinstance(added_tokens, bool):
                    tokens += added_tokens
                if isinstance(added_cost, int) and not isinstance(added_cost, bool):
                    cost += added_cost
                # What the agents this one called spent is this one's spend too, for
                # whoever called it.
                charge(run, _whole(added_tokens), _whole(added_cost))
                if outcome.get("stop"):
                    _remember_usage(
                        run,
                        tokens_in_total,
                        tokens_out_total,
                        cost,
                        steps,
                        usage_source=usage_source,
                    )
                    _finish(store, run, assistant, str(outcome.get("answer") or ""), previews)
                    return True
            else:
                invalid = _argument_problem(by_name.get(name), call)
                if invalid:
                    repairs += 1
                    outcome = _schema_outcome(call, name, invalid, used_calls)
                    _audit(
                        store,
                        run,
                        "run.retried",
                        str(call.get("id") or ""),
                        {"reason": "schema"},
                        outcome="failure",
                    )
                    if repairs > repair_cap:
                        _stop_error(
                            store, run, assistant, _terminal_text(), code="repair_exhausted"
                        )
                        return True
                else:
                    # Independent calls in this reply run together, up to the budget.
                    group = [call]
                    width = parallel_width(limits)
                    if width > 1 and runs_alongside(name, call, by_name.get(name)):
                        for ahead, nxt in enumerate(calls[position + 1 :], start=position + 1):
                            if len(group) >= width or used_calls >= limits["max_tool_calls"]:
                                break
                            if not isinstance(nxt, dict):
                                break
                            ahead_name = str(nxt.get("name") or "")
                            if not runs_alongside(ahead_name, nxt, by_name.get(ahead_name)):
                                break
                            group.append(nxt)
                            ran_together.add(ahead)
                            used_calls += 1
                    retrying = consecutive_errors > 0
                    outcomes = await asyncio.gather(
                        *(
                            run_sync(
                                _act,
                                store,
                                run,
                                assistant,
                                grouped,
                                by_name,
                                used_calls - len(group) + offset + 1,
                                retry=retrying,
                                limit_s=_tool_limit_s(limits, started, grouped, by_name),
                            )
                            for offset, grouped in enumerate(group)
                        )
                    )
                    for grouped, outcome in zip(group, outcomes, strict=True):
                        if outcome is None:
                            return True
                        _note_tool(
                            outcome,
                            grouped,
                            messages,
                            previews,
                            batch_images,
                            by_name,
                            openai_tools,
                            offered,
                            deferred,
                        )
                        failed = bool(outcome["failed"])
                        failed_open = failed_open or failed
                        consecutive_errors = consecutive_errors + 1 if failed else 0
                        if failed and planning_enabled(definition, documents=documents_turn):
                            run["needs_replan"] = True
                            planned = False
                        if consecutive_errors >= failure_cap:
                            _stop_error(
                                store,
                                run,
                                assistant,
                                "The tool kept failing, so this run stopped.",
                            )
                            return True
                    continue
            if outcome is None:
                return True
            failed = bool(outcome["failed"])
            failed_open = failed_open or failed
            consecutive_errors = consecutive_errors + 1 if failed else 0
            preview = outcome["preview"]
            if isinstance(preview, dict):
                previews.append(preview)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": str(call.get("id") or ""),
                    "content": str(outcome["wrapped"]),
                }
            )
            produced = outcome.get("images")
            if isinstance(produced, list):
                batch_images.extend(produced)
            if deferred and str(call.get("name")) in _SEARCH_TOOL_NAMES:
                _add_found_tools(outcome.get("structured"), by_name, openai_tools, offered)
            if failed and planning_enabled(definition, documents=documents_turn):
                run["needs_replan"] = True
                planned = False
            if consecutive_errors >= failure_cap:
                _stop_error(
                    store,
                    run,
                    assistant,
                    "The tool kept failing, so this run stopped.",
                )
                return True
        if batch_images:
            # Every tool call in the batch is answered above; only now may a user
            # message carry the pictures the batch produced to a model that can see
            # them (M40-T06). The vision-alias description path does a model call, so
            # it runs off the loop thread under the remaining time budget.
            shown = await run_sync(
                build_image_message,
                store,
                run,
                batch_images,
                alias=alias,
                limit_s=_time_left(limits, started),
            )
            if isinstance(shown, dict):
                messages.append(shown)


def _provider_error(turn: dict[str, object]) -> bool:
    calls = turn.get("tool_calls")
    if isinstance(calls, list) and calls:
        return False
    text = str(turn.get("text") or "")
    return text.startswith("The model provider")


async def _flush_run(store: Any) -> None:
    if getattr(store, "durable_engine", None) is None:
        return
    from ar_domain.durable.flush import flush_store  # noqa: PLC0415

    await flush_store(store)


def _remember_usage(
    run: dict[str, object],
    tokens_in: int,
    tokens_out: int,
    cost: int,
    steps: int,
    *,
    usage_source: str = "",
) -> None:
    recorded: dict[str, object] = {
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "cost_micros": cost,
        "steps": steps,
    }
    if usage_source:
        recorded["usage_source"] = usage_source
    # What the agents this run called used is kept as it was recorded while they ran.
    earlier = run.get("usage")
    called = earlier.get("subagents") if isinstance(earlier, dict) else None
    if isinstance(called, dict):
        recorded["subagents"] = called
    run["usage"] = recorded


def _whole(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return max(0, value)


def _charge_budget(tokens: int, prompt_seen: int, step_in: int, step_out: int) -> tuple[int, int]:
    """Return the new budget total and the prompt size just reported.

    ``step_in`` is the whole prompt. Only the tokens that were not in the
    previous prompt count, together with this step's output.
    """
    growth = step_in if prompt_seen <= 0 else max(0, step_in - prompt_seen)
    return tokens + growth + step_out, step_in


def price_step(
    store: Any, run: dict[str, object], alias: str, tokens_in: int, tokens_out: int
) -> tuple[int, str | None]:
    """Cost of one model call from the resolved model's prices (spec 17 §2)."""
    pricing = getattr(store, "model_cost", None)
    if pricing is None:
        return 0, None
    try:
        tenant_id = uuid.UUID(str(run.get("tenant_id")))
    except ValueError:
        return 0, None
    cost, model_id = pricing(tenant_id, alias, tokens_in, tokens_out)
    return int(cost), model_id


def note_model_usage(
    store: Any,
    run: dict[str, object],
    alias: str,
    model_id: str | None,
    *,
    step: int | str,
    tokens_in: int,
    tokens_out: int,
) -> None:
    """One input and one output usage event per model call, priced separately.

    ``step`` is the loop step, or a name for a call outside the loop (``memory``).
    """
    from ar_domain.usage.logic import UsageRecord  # noqa: PLC0415
    from ar_domain.usage.service import note  # noqa: PLC0415

    tenant = str(run.get("tenant_id") or "")
    if not tenant or not hasattr(store, "usage"):
        return
    run_id = str(run.get("id"))
    now = utcnow()
    user = str(run["user_id"]) if run.get("user_id") else None
    agent = str(run["agent_id"]) if run.get("agent_id") else None
    in_cost, _ = price_step(store, run, alias, tokens_in, 0)
    out_cost, _ = price_step(store, run, alias, 0, tokens_out)
    for metric, quantity, cost, suffix in (
        ("model_input_tokens", tokens_in, in_cost, "in"),
        ("model_output_tokens", tokens_out, out_cost, "out"),
    ):
        note(
            store,
            UsageRecord(
                tenant,
                now,
                metric,
                quantity,
                cost,
                f"mg:{run_id}:{step}:{suffix}",
                user_id=user,
                agent_id=agent,
                model_alias=alias,
                source="model-gateway",
                run_id=run_id,
                model_id=model_id,
            ),
        )


def _definition(store: Any, run: dict[str, object]) -> dict[str, object] | None:
    version = store.versions.get(run.get("agent_version_id"))
    definition = version.get("definition") if isinstance(version, dict) else None
    if not isinstance(definition, dict):
        return None
    return definition


def _index(tools: list[dict[str, object]]) -> dict[str, dict[str, object]]:
    found: dict[str, dict[str, object]] = {}
    for row in tools:
        model_name = str(row.get("model_name") or "")
        qualified = str(row.get("qualified_name") or "")
        if model_name:
            found[model_name] = row
        if qualified:
            found[qualified] = row
    return found


def _openai_tool(row: dict[str, object]) -> dict[str, object]:
    parameters = row.get("parameters")
    if not isinstance(parameters, dict):
        parameters = {"type": "object", "properties": {}}
    return {
        "type": "function",
        "function": {
            "name": str(row.get("model_name") or row.get("qualified_name") or "tool"),
            "description": str(row.get("description") or ""),
            "parameters": parameters,
        },
    }


# Above the tool-count threshold the model is sent these always-available tools and the
# search tool; it finds the rest with a search, and a found tool's schema is added to the
# next call (M39-T04).
_CORE_WHEN_SEARCHING = frozenset(
    {
        "files.read",
        "files.list",
        "session.plan_update",
        "session.search",
        "skills.load",
        "documents.list",
        "documents.outline",
        "documents.read",
        "documents.search",
        "documents.tables",
        "documents.map",
        "documents.extract",
        "image.ask",
    }
)
_DOCUMENT_READ = (
    ("documents.list", "documents__list"),
    ("documents.outline", "documents__outline"),
    ("documents.read", "documents__read"),
    ("documents.search", "documents__search"),
    ("documents.tables", "documents__tables"),
    ("documents.map", "documents__map"),
    ("documents.extract", "documents__extract"),
)
_SEARCH_TOOL_NAMES = frozenset({"session__search", "tools__search"})


def _closest(
    store: Any,
    version_id: uuid.UUID,
    user_id: uuid.UUID,
    request: str,
    held: list[dict[str, object]],
) -> list[dict[str, object]]:
    """The agent's tools ranked closest to the request, up to its ``tool_search.top_k``.

    The same ranking ``session.search`` uses. A turn with no text adds nothing.
    """
    if not request.strip():
        return []
    ranked = (
        ToolPipeline(store)
        .resolve_catalog(agent_version_id=version_id, user_id=user_id, query=request)
        .get("tools")
    )
    have = {str(row.get("qualified_name")) for row in held}
    return [
        row
        for row in (ranked if isinstance(ranked, list) else [])
        if isinstance(row, dict) and str(row.get("qualified_name")) not in have
    ]


def _spec_name(spec: dict[str, object]) -> str:
    """The model-facing name of an OpenAI tool spec."""
    function = spec.get("function")
    return str(function.get("name")) if isinstance(function, dict) else ""


def _catalogue_row(store: Any, qualified: str, model_name: str) -> dict[str, object] | None:
    """A catalogue row for an always-available tool, so it can be offered unbound."""
    for row in getattr(store, "tool_versions", {}).values():
        if isinstance(row, dict) and row.get("qualified_name") == qualified:
            return {
                "model_name": model_name,
                "qualified_name": qualified,
                "description": row.get("description"),
                "parameters": row.get("input_schema"),
                "risk_class": row.get("risk_class"),
                "tool_version_id": str(row.get("id")),
            }
    return None


_KNOWLEDGE_SEARCH = "knowledge.search"
# How much of each found passage the model reads. The prompt's own passages are as long.
_FOUND_CHARS = 2000


def _found_text(
    run: dict[str, object], structured: object, qualified: str, call_id: str
) -> str | None:
    """What the model reads for a knowledge search: each passage under its run number.

    The search's own listing numbers its hits from one, which collides with the passages
    already in the prompt, and the answer's citations then pointed at the wrong source.
    Each hit is added to the run's passages and shown under the number a citation to it
    will have. None when the search found nothing, so the gateway's text stands.
    """
    hits = structured.get("hits") if isinstance(structured, dict) else None
    if not isinstance(hits, list) or not hits:
        return None
    from ar_domain.knowledge.dates import date_note  # noqa: PLC0415
    from ar_domain.knowledge.members import number_found  # noqa: PLC0415

    numbers = number_found(run, hits)
    rows = [hit for hit in hits if isinstance(hit, dict)]
    lines = []
    for number, hit in zip(numbers, rows, strict=True):
        source = str(hit.get("uri") or "")
        label = (
            f"{hit.get('title') or 'Source'}" + (f" ({source})" if source else "") + date_note(hit)
        )
        body = str(hit.get("text") or hit.get("snippet") or "")[:_FOUND_CHARS]
        lines.append(f"[{number}] {label}\n{body}")
    return wrap_tool_result(tool=qualified, call_id=call_id, content="\n\n".join(lines))


def _model_text(
    result: dict[str, object], qualified: str, call_id: str, text: str, *, failed: bool
) -> str:
    """What the model reads for one tool call: the gateway's whole wrapped result.

    The preview is the short copy kept for the screen and the stored row. Giving the
    model that copy cut every longer result off with no way to read the rest; fitting
    the prompt is the context step's job, by the agent's own setting.
    """
    whole = result.get("wrapped")
    if not failed and isinstance(whole, str) and whole:
        return whole
    return wrap_tool_result(tool=qualified, call_id=call_id, content=text or "empty")


def _offer_document_tools(
    store: Any,
    tools: list[dict[str, object]],
    by_name: dict[str, dict[str, object]],
    definition: dict[str, object],
) -> tuple[list[dict[str, object]], dict[str, dict[str, object]]]:
    """Offer the read-side document tools on a turn that has files, without a binding."""
    offered = list(tools)
    for qualified, model_name in _DOCUMENT_READ:
        if qualified in by_name:
            continue
        row = _catalogue_row(store, qualified, model_name)
        if row is None:
            continue
        offered.append(row)
        by_name[model_name] = row
        by_name[qualified] = row
    model = definition.get("model") if isinstance(definition, dict) else None
    alias = ""
    if isinstance(model, dict):
        raw = model.get("vision_alias") or model.get("visionAlias")
        alias = str(raw or "").strip()
    if alias and "image.ask" not in by_name:
        row = _catalogue_row(store, "image.ask", "image__ask")
        if row is not None:
            offered.append(row)
            by_name["image__ask"] = row
            by_name["image.ask"] = row
    return offered, by_name


def _offer_retrieve(
    store: Any,
    run: dict[str, object],
    by_name: dict[str, dict[str, object]],
    openai_tools: list[dict[str, object]],
    offered: set[str],
) -> None:
    """Offer the tool a shortened result points at, whether or not the agent binds it."""
    from ar_domain.loop.context import RETRIEVE, has_shortened  # noqa: PLC0415

    if not has_shortened(run):
        return
    row = by_name.get(RETRIEVE) or _catalogue_row(store, RETRIEVE, RETRIEVE.replace(".", "__"))
    if row is None:
        return
    by_name[RETRIEVE] = row
    by_name[str(row["model_name"])] = row
    spec = _openai_tool(row)
    if _spec_name(spec) not in offered:
        openai_tools.append(spec)
        offered.add(_spec_name(spec))


def _search_tool_row(store: Any) -> dict[str, object] | None:
    """The catalogue row for ``session.search``, so the search tool can always be offered."""
    return _catalogue_row(store, "session.search", "session__search")


def _add_found_tools(
    structured: object,
    by_name: dict[str, dict[str, object]],
    openai_tools: list[dict[str, object]],
    offered: set[str],
) -> int:
    """Add a search result's tool schemas to the model's next call."""
    if not isinstance(structured, dict):
        return 0
    found = structured.get("tools")
    if not isinstance(found, list):
        return 0
    added = 0
    for item in found:
        qualified = str(item.get("qualified_name")) if isinstance(item, dict) else ""
        row = by_name.get(qualified)
        if not isinstance(row, dict):
            continue
        spec = _openai_tool(row)
        name = _spec_name(spec)
        if name in offered:
            continue
        openai_tools.append(spec)
        offered.add(name)
        added += 1
    return added


def _wire_calls(calls: list[object]) -> list[dict[str, object]]:
    import orjson  # noqa: PLC0415

    wired: list[dict[str, object]] = []
    for index, call in enumerate(calls):
        if not isinstance(call, dict):
            continue
        raw = call.get("arguments_raw")
        if isinstance(raw, str) and raw.strip():
            encoded = raw
        else:
            arguments = call.get("arguments")
            payload = arguments if isinstance(arguments, dict) else {}
            encoded = orjson.dumps(payload).decode()
        wired.append(
            {
                "id": str(call.get("id") or f"call_{index}"),
                "type": "function",
                "function": {
                    "name": str(call.get("name") or ""),
                    "arguments": encoded,
                },
            }
        )
    return wired


def _time_left(limits: dict[str, int], started: float) -> float:
    """Seconds of the run's wall clock a tool call may still use, and never under one."""
    return max(1.0, limits["max_wall_clock_s"] - (time.monotonic() - started))


def _tool_limit_s(
    limits: dict[str, int],
    started: float,
    call: dict[str, object],
    by_name: dict[str, dict[str, object]],
) -> float:
    """How long this tool call may wait before the loop stops it.

    The remaining wall clock is the usual bound. ``documents.extract`` may be configured
    longer than that clock, and the gateway client waits the tool timeout plus grace, so
    this limit is at least that wait.
    """
    remaining = _time_left(limits, started)
    name = str(call.get("name") or "")
    bound = by_name.get(name)
    qualified = str(bound.get("qualified_name") or "") if isinstance(bound, dict) else ""
    if not qualified:
        qualified = name.replace("__", ".")
    if qualified != "documents.extract":
        return remaining
    from ar_domain.tools.pipeline import caller_wait_s  # noqa: PLC0415

    version: dict[str, object] = {"qualified_name": qualified}
    if isinstance(bound, dict):
        version = bound
    return max(remaining, caller_wait_s(version))


def _remaining(limits: dict[str, int], started: float) -> float:
    """Seconds left on the run clock. Zero means the next model call must not start."""
    return limits["max_wall_clock_s"] - (time.monotonic() - started)


def _configured_max_tokens(definition: dict[str, object] | None) -> int | None:
    """``model.params.max_output_tokens`` when the agent sets it.

    Otherwise an agent with ``output.maxWords`` gets a ceiling well above that length, so
    an answer that ignores the rule cannot run on, and one that keeps it is never cut.
    """
    model = definition.get("model") if isinstance(definition, dict) else None
    params = model.get("params") if isinstance(model, dict) else None
    if isinstance(params, dict):
        for key in ("max_output_tokens", "maxOutputTokens"):
            value = params.get(key)
            if isinstance(value, int) and not isinstance(value, bool) and value > 0:
                return value
    from ar_domain.workspace.turn import max_words  # noqa: PLC0415

    words = max_words(definition)
    return max(_LENGTH_FLOOR_TOKENS, words * _TOKENS_PER_WORD_CEILING) if words else None


# About 1.3 tokens a word in English prose, plus citations and markup; four is far above
# what a kept limit needs, so the ceiling only stops an answer that ignored it.
_TOKENS_PER_WORD_CEILING = 4
_LENGTH_FLOOR_TOKENS = 256


def _model_window(store: Any, run: dict[str, object]) -> int | None:
    finder = getattr(store, "_alias_target", None)
    if not callable(finder):
        return None
    try:
        tenant = uuid.UUID(str(run.get("tenant_id")))
    except ValueError:
        return None
    found = finder(tenant, model_alias_for(store, run))
    if not isinstance(found, tuple) or len(found) < 2 or not isinstance(found[1], dict):
        return None
    raw = found[1].get("context_window")
    if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
        return raw
    return None


def _prompt_budget(
    store: Any, run: dict[str, object], limits: dict[str, int], definition: dict[str, object]
) -> int:
    """The prompt cap: the run budget, and the model's window minus the reserved answer."""
    cap = limits["max_tokens"]
    window = _model_window(store, run)
    if window is None:
        return cap
    reserve = _configured_max_tokens(definition) or 1024
    return min(cap, max(256, window - reserve))


def _accepted_keywords(fn: object) -> set[str] | None:
    import inspect  # noqa: PLC0415

    try:
        params = inspect.signature(fn).parameters  # type: ignore[arg-type]
    except TypeError, ValueError:
        return None
    if any(item.kind is inspect.Parameter.VAR_KEYWORD for item in params.values()):
        return None
    return set(params)


async def _ask(
    store: Any,
    messages: list[dict[str, object]],
    tools: list[dict[str, object]],
    *,
    run: dict[str, object],
    alias: str,
    limits: dict[str, int],
    started: float,
    definition: dict[str, object] | None,
    response_format: dict[str, object] | None,
) -> dict[str, object] | None:
    """One model call. Extra arguments are passed only when this store's method accepts them."""
    fn = store.complete_turn
    kwargs: dict[str, object] = {
        "tenant_id": uuid.UUID(str(run["tenant_id"])),
        "model_alias": alias,
    }
    extra = {
        "budget_s": max(0.0, _remaining(limits, started)),
        "max_tokens": _configured_max_tokens(definition),
        "response_format": response_format,
    }
    accepted = _accepted_keywords(fn)
    for key, value in extra.items():
        if value is None:
            continue
        if accepted is None or key in accepted:
            kwargs[key] = value
    result: dict[str, object] | None = await fn(messages, tools, **kwargs)
    return result


def _estimate_step(messages: list[dict[str, object]], turn: dict[str, object]) -> tuple[int, int]:
    """A flagged estimate when the provider sent no usage object."""
    from ar_domain.models.request import estimate_prompt_tokens, estimate_text_tokens  # noqa: PLC0415

    calls = turn.get("tool_calls")
    call_text = ""
    if isinstance(calls, list):
        call_text = " ".join(
            str(item.get("name") or "") for item in calls if isinstance(item, dict)
        )
    output = estimate_text_tokens(str(turn.get("text") or "") + call_text)
    return estimate_prompt_tokens(messages), output


def _merge_source(current: str, step: str) -> str:
    if not current or current == step:
        return step
    return "mixed"


def _note_tool(  # noqa: PLR0917
    outcome: dict[str, object],
    call: dict[str, object],
    messages: list[dict[str, object]],
    previews: list[dict[str, object]],
    batch_images: list[dict[str, object]],
    by_name: dict[str, dict[str, object]],
    openai_tools: list[dict[str, object]],
    offered: set[str],
    deferred: bool,  # noqa: FBT001
) -> None:
    """Record one finished tool call on the turn."""
    preview = outcome.get("preview")
    if isinstance(preview, dict):
        previews.append(preview)
    messages.append(
        {
            "role": "tool",
            "tool_call_id": str(call.get("id") or ""),
            "content": str(outcome.get("wrapped") or ""),
        }
    )
    produced = outcome.get("images")
    if isinstance(produced, list):
        batch_images.extend(item for item in produced if isinstance(item, dict))
    if deferred and str(call.get("name") or "") in _SEARCH_TOOL_NAMES:
        _add_found_tools(outcome.get("structured"), by_name, openai_tools, offered)


def parallel_width(limits: dict[str, int]) -> int:
    """How many independent tool calls may run at once. At least one."""
    raw = limits.get("max_parallel_tool_calls", 1)
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 1:
        return 1
    return raw


def runs_alongside(name: str, call: dict[str, object], bound: dict[str, object] | None) -> bool:
    """A call that can run beside others: no child agent, no schema repair, no approval class.

    A call that pauses for a person, or that starts other agents, stays on its own so the
    run can stop at that call.
    """
    from ar_domain.orchestration.engine import ORCHESTRATION_NAMES  # noqa: PLC0415

    if name in ORCHESTRATION_NAMES or name.replace("__", ".") == "documents.map":
        return False
    if _argument_problem(bound, call):
        return False
    risk = str((bound or {}).get("risk_class") or "R0")
    return risk in {"R0", "R1"}


TOOLS_CLOSED = (
    "Not run: this answer has used every tool call it may make. Answer now from what "
    "the earlier tool results and passages say, and say plainly what you could not check."
)


def close_tools(
    run: dict[str, object], messages: list[dict[str, object]], calls: list[object]
) -> None:
    """Answer each call past the tool-call limit with why it was not run, and offer no
    more tools this turn, so the next model call writes the answer (spec 07 §Budgets).

    Before, the run stopped here and the person got the stop notice instead of an answer,
    although the passages it had already found usually answered the question.
    """
    run["tools_closed"] = True
    messages.extend(
        {"role": "tool", "tool_call_id": str(call.get("id") or ""), "content": TOOLS_CLOSED}
        for call in calls
        if isinstance(call, dict)
    )


def _over(  # noqa: PLR0917
    limits: dict[str, int], steps: int, tokens: int, cost: int, started: float, tool_calls: int
) -> str | None:
    return budget_exceeded(
        steps=steps,
        tokens=max(tokens, 1),
        cost_micros=cost,
        elapsed_s=int(time.monotonic() - started),
        tool_calls=tool_calls,
        budget=limits,
    )


def _repair_text(kind: str, detail: str) -> str:
    from ar_domain.loop.repair import repair_prompt  # noqa: PLC0415

    return repair_prompt(kind, detail)


def _terminal_text() -> str:
    from ar_domain.loop.repair import TERMINAL  # noqa: PLC0415

    return TERMINAL


def _fit_context(
    store: Any,
    run: dict[str, object],
    messages: list[dict[str, object]],
    limits: dict[str, int],
    definition: dict[str, object],
    *,
    force: bool = False,
) -> list[dict[str, object]]:
    from ar_domain.loop.context import context_book, context_limits, fit_messages  # noqa: PLC0415

    settings = context_limits(definition)
    cap = _prompt_budget(store, run, limits, definition)
    if force:
        cap = max(256, cap // 2)
    fitted, note = fit_messages(
        messages,
        max_tokens=cap,
        retained=context_book(run),
        tool_result_max_tokens=int(settings["tool_result_max_tokens"]),
        threshold=0.0 if force else settings["compaction_threshold"],
    )
    if note is not None:
        run["compaction"] = note
        store._emit(run, "context.compacted", note)
    return fitted


def _note_endpoint(store: Any, run: dict[str, object], turn: dict[str, object], step: int) -> None:
    endpoint = turn.get("endpoint_id")
    model = turn.get("answered_model")
    resolved = turn.get("resolved_model_id")
    named = turn.get("model_alias")
    alias = (
        named.strip() if isinstance(named, str) and named.strip() else model_alias_for(store, run)
    )
    if isinstance(resolved, str) and resolved:
        run["resolved_model_id"] = resolved
    if isinstance(model, str) and model:
        run["answered_model"] = model
        assistant = store.messages.get(run.get("assistant_message_id"))
        if isinstance(assistant, dict):
            assistant["answered_model"] = model
            assistant["model_alias"] = alias
            registry = turn.get("model_id")
            if registry:
                assistant["model_id"] = registry
                run["model_id"] = registry
            if isinstance(resolved, str) and resolved:
                assistant["resolved_model_id"] = resolved
    trace = run.get("model_trace")
    rows = list(trace) if isinstance(trace, list) else []
    step_model = {
        "step": step,
        "model_alias": alias,
        "model": str(model or ""),
        "resolved_model_id": str(resolved or ""),
    }
    rows.append(step_model)
    run["model_trace"] = rows
    store._emit(run, "model.called", step_model)
    if turn.get("fallback") is True:
        store._emit(
            run,
            "warning",
            {
                "code": "model_fallback_used",
                "message": "A fallback model answered this step.",
            },
        )
    if not isinstance(endpoint, str) or not endpoint:
        return
    step_model["endpoint_id"] = endpoint
    _audit(
        store,
        run,
        "run.model_answered",
        str(run.get("id")),
        {"step": step, "endpoint_id": endpoint, "model": str(model or "")},
    )


def _argument_problem(bound: dict[str, object] | None, call: dict[str, object]) -> str | None:
    """A parse error, or a schema error. A parse error is never executed as ``{}``."""
    error = call.get("arguments_error")
    if isinstance(error, str) and error.strip():
        return error.strip()
    return _invalid_args(bound, call)


def _invalid_args(bound: dict[str, object] | None, call: dict[str, object]) -> str | None:
    if not isinstance(bound, dict):
        return None
    schema = bound.get("parameters")
    if not isinstance(schema, dict):
        schema = bound.get("input_schema")
    if not isinstance(schema, dict):
        return None
    arguments = call.get("arguments")
    payload = arguments if isinstance(arguments, dict) else {}
    from ar_domain.tools.logic import schema_errors  # noqa: PLC0415

    return schema_errors(schema, payload)


def _schema_outcome(
    call: dict[str, object], name: str, detail: str, attempt: int
) -> dict[str, object]:
    text = _repair_text("schema", detail)
    return {
        "failed": True,
        "preview": {
            "qualified_name": name,
            "status": "failed",
            "result_preview": text,
            "attempt": attempt,
            "error": {"code": "validation_failed", "message": detail},
        },
        "wrapped": wrap_tool_result(
            tool=name or "tool", call_id=str(call.get("id") or ""), content=text
        ),
        "images": [],
        "structured": {},
    }


async def _take_plan(
    store: Any,
    run: dict[str, object],
    messages: list[dict[str, object]],
    alias: str,
    *,
    repairing: bool,
    limits: dict[str, int],
    started: float,
) -> bool:
    from ar_domain.loop.planning import PLAN_INSTRUCTION, parse_plan, replan_instruction  # noqa: PLC0415

    prompt = PLAN_INSTRUCTION
    if repairing:
        prompt = replan_instruction("a tool call failed")
    if _remaining(limits, started) <= 0:
        return True
    turn = await _ask(
        store,
        [*messages, {"role": "user", "content": prompt}],
        [],
        run=run,
        alias=alias,
        limits=limits,
        started=started,
        definition=_definition(store, run),
        response_format=None,
    )
    text = str(turn.get("text") or "") if isinstance(turn, dict) else ""
    items, error = parse_plan(text)
    if items is None:
        items = [{"id": "1", "title": "Answer the request", "status": "in_progress"}]
        error = error or "plan was not JSON"
    conversation = store.conversations.get(run.get("conversation_id"))
    if isinstance(conversation, dict):
        conversation["plan"] = items
    store._emit(run, "plan.updated", {"items": items})
    _audit(
        store,
        run,
        "run.planned",
        str(run.get("id")),
        {"count": len(items), "replan": repairing, "parse_error": error},
    )
    return True


def _plan(store: Any, run: dict[str, object], calls: list[object]) -> None:
    items = []
    for index, call in enumerate(calls):
        if not isinstance(call, dict):
            continue
        name = str(call.get("name") or "tool").replace("__", ".")
        # ``auto`` marks a step the runtime wrote, so the runtime settles it when the run ends.
        items.append({"id": str(index + 1), "title": name, "status": "in_progress", "auto": True})
    if not items:
        return
    conversation = store.conversations.get(run.get("conversation_id"))
    if isinstance(conversation, dict):
        conversation["plan"] = items
    store._emit(run, "plan.updated", {"items": items})
    _audit(store, run, "run.planned", str(run.get("id")), {"count": len(items)})


def _act(  # noqa: PLR0917
    store: Any,
    run: dict[str, object],
    assistant: dict[str, object],
    call: dict[str, object],
    by_name: dict[str, dict[str, object]],
    attempt: int,
    *,
    retry: bool,
) -> dict[str, object] | None:
    name = str(call.get("name") or "")
    bound = by_name.get(name)
    arguments = call.get("arguments")
    payload = arguments if isinstance(arguments, dict) else {}
    model_call_id = str(call.get("id") or f"call_{attempt}")
    if bound is None:
        missing = {
            "qualified_name": name,
            "status": "failed",
            "result_preview": "That tool is not available to this agent.",
            "attempt": attempt,
        }
        store._emit(
            run,
            "tool_call.failed",
            {
                "tool_call_id": model_call_id,
                "qualified_name": name,
                "status": "failed",
                "attempt": attempt,
                "error": {"code": "not_found", "message": missing["result_preview"]},
            },
        )
        _audit(
            store,
            run,
            "tool.called",
            model_call_id,
            {"status": "failed", "attempt": attempt},
            outcome="failure",
        )
        return {
            "failed": True,
            "preview": missing,
            "wrapped": wrap_tool_result(
                tool=name or "tool",
                call_id=model_call_id,
                content="That tool is not available to this agent.",
            ),
        }
    qualified = str(bound.get("qualified_name") or name)
    used_tools = run.get("tools_used")
    names = [str(item) for item in used_tools] if isinstance(used_tools, list) else []
    if qualified not in names:
        names.append(qualified)
    run["tools_used"] = names
    version_id = uuid.UUID(str(bound["tool_version_id"]))
    digest = call_args_hash(str(version_id), payload)
    store._emit(
        run,
        "tool_call.started",
        {
            "tool_call_id": model_call_id,
            "model_call_id": model_call_id,
            "qualified_name": qualified,
            "title": qualified,
            "risk_class": bound.get("risk_class"),
            "attempt": attempt,
        },
    )
    result = execute_tool(
        store,
        {
            "tenant_id": run.get("tenant_id"),
            "user_id": run.get("user_id"),
            "run_id": run.get("id"),
            "agent_id": run.get("agent_id"),
            "agent_version_id": run.get("agent_version_id"),
            "tool_version_id": version_id,
            "arguments": payload,
            "args_hash": digest,
            "model_call_id": model_call_id,
            "step": attempt,
            "call_index": attempt,
            "query_id": run.get("query_id"),
            "permissions": permissions_of(run),
        },
    )
    if result.get("status") == "awaiting_approval":
        from ar_domain.tools.chat_loop import _pause  # noqa: PLC0415

        _pause(
            store,
            run,
            assistant,
            {
                "tool_version_id": version_id,
                "qualified_name": qualified,
                "risk_class": bound.get("risk_class"),
                "arguments": payload,
            },
            result,
            payload,
        )
        return None
    failed = result.get("status") != "succeeded"
    event = "tool_call.failed" if failed else "tool_call.completed"
    error_body = result.get("error")
    _audit(
        store,
        run,
        "tool.called",
        str(result.get("tool_call_id") or model_call_id),
        {"status": result.get("status"), "attempt": attempt, "args_hash": digest},
        outcome="failure" if failed else "success",
    )
    if retry:
        _audit(
            store,
            run,
            "run.retried",
            str(result.get("tool_call_id") or model_call_id),
            {"attempt": attempt},
            outcome="failure" if failed else "success",
        )
    text = str(result.get("result_preview") or "")
    if failed and isinstance(error_body, dict):
        text = str(error_body.get("message") or text)
    if failed:
        text = f"The tool call failed: {text or 'no reason was given'}"
    preview: dict[str, object] = {
        "qualified_name": qualified,
        "status": result.get("status"),
        "result_preview": result.get("result_preview"),
        "attempt": attempt,
        "error": error_body,
    }
    structured = result.get("structured")
    if isinstance(structured, dict) and isinstance(structured.get("presentation"), dict):
        preview["presentation"] = structured["presentation"]
    store._emit(
        run,
        event,
        {
            "tool_call_id": result.get("tool_call_id") or model_call_id,
            "qualified_name": qualified,
            "status": result.get("status"),
            "result_preview": result.get("result_preview"),
            "presentation": preview.get("presentation"),
            "error": error_body,
            "attempt": attempt,
            "latency_ms": result.get("latency_ms"),
        },
    )
    wrapped = _model_text(result, qualified, model_call_id, text, failed=failed)
    if qualified == _KNOWLEDGE_SEARCH and not failed:
        wrapped = _found_text(run, structured, qualified, model_call_id) or wrapped
    return {
        "failed": failed,
        "preview": preview,
        "wrapped": wrapped,
        "images": collect_images(store, structured, run.get("tenant_id")),
        "structured": structured,
    }


def _checked(
    store: Any, run: dict[str, object], answer: str, *, failed_open: bool, tool_calls: int
) -> str:
    from ar_domain.loop.repair import (  # noqa: PLC0415
        acknowledges_failure,
        apply_tool_failure,
        still_failing,
    )

    if failed_open:
        # A tool that failed and then worked on a later call has recovered.
        ran = sorted(
            (
                row
                for row in getattr(store, "tool_calls", {}).values()
                if isinstance(row, dict) and str(row.get("run_id")) == str(run.get("id"))
            ),
            key=lambda row: str(row.get("created_at") or ""),
        )
        failed_open = still_failing(ran) if ran else True
    hidden = failed_open and not acknowledges_failure(answer)
    if hidden:
        answer = f"{answer}\n\nA tool call failed and was not recovered."
    assistant = store.messages.get(run.get("assistant_message_id"))
    notice = None
    if isinstance(assistant, dict):
        notice = apply_tool_failure(assistant, failed_open=failed_open)
    if notice is not None:
        store._emit(run, "warning", {"code": notice["code"], "message": notice["message"]})
    _audit(
        store,
        run,
        "run.checked",
        str(run.get("id")),
        {"tool_calls": tool_calls, "recovered": not failed_open},
        outcome="failure" if failed_open else "success",
    )
    return answer


def _artifact_parts(store: Any, previews: list[dict[str, object]]) -> list[dict[str, object]]:
    """File and image parts a tool stored, once each, so :run can return the chart."""
    parts: list[dict[str, object]] = []
    seen: set[str] = set()
    files = getattr(store, "files", {})
    for preview in previews:
        presentation = preview.get("presentation") if isinstance(preview, dict) else None
        listed = presentation.get("files") if isinstance(presentation, dict) else None
        if not isinstance(listed, list):
            continue
        for item in listed:
            if not isinstance(item, dict):
                continue
            file_id = str(item.get("file_id") or item.get("fileId") or "")
            if not file_id or file_id in seen:
                continue
            seen.add(file_id)
            meta = files.get(file_id) if isinstance(files, dict) else None
            if not isinstance(meta, dict):
                try:
                    meta = files.get(uuid.UUID(file_id)) if isinstance(files, dict) else None
                except ValueError:
                    meta = None
            name = str((meta or {}).get("name") or item.get("name") or "")
            mime = str((meta or {}).get("mime_type") or item.get("mime_type") or "")
            kind = "image" if mime.startswith("image/") or name.lower().endswith(".png") else "file"
            parts.append(
                {
                    "type": kind,
                    "file_id": file_id,
                    "name": name,
                    "mime_type": mime or "application/octet-stream",
                }
            )
    return parts


def _with_trace(store: Any, answer: str, run: dict[str, object]) -> list[dict[str, object]]:
    """The answer, then a citation part for each source it rests on.

    Knowledge passages placed in the prompt come first. A passage of an attached document
    follows when the answer repeats its anchor.
    """
    from ar_domain.documents.cited import cited_parts  # noqa: PLC0415
    from ar_domain.workspace.turn import citation_parts  # noqa: PLC0415

    retrieval = run.get("retrieval")
    retrieved = citation_parts(retrieval, answer)
    held = retrieval.get("hits") if isinstance(retrieval, dict) else None
    numbered = len(held) if isinstance(held, list) else 0
    cited = cited_parts(store, run, answer, start=numbered + 1)
    from ar_domain.documents.sections import tools_part  # noqa: PLC0415

    reading = tools_part(run)
    extra = [reading] if reading else []
    return [{"type": "text", "text": answer}, *retrieved, *cited, *extra]


def _emit_trace(store: Any, run: dict[str, object], assistant_id: object) -> None:
    retrieval = run.get("retrieval")
    if isinstance(retrieval, dict):
        from ar_domain.knowledge.retrieved import retrieval_record  # noqa: PLC0415

        record = retrieval_record(str(retrieval.get("query") or ""), retrieval)
        store._emit(
            run,
            "knowledge.retrieved",
            {
                "message_id": str(assistant_id),
                "used_chars": retrieval.get("used_chars"),
                "hits": len(retrieval.get("hits") or []),
                "passages": record["passages"] if isinstance(record, dict) else [],
                "query": record["query"] if isinstance(record, dict) else "",
            },
        )
    loaded = run.get("loaded_skill")
    if isinstance(loaded, dict):
        store._emit(
            run,
            "skill.loaded",
            {
                "message_id": str(assistant_id),
                "slug": loaded.get("slug"),
                "reason": loaded.get("reason"),
            },
        )


def keep_one_reply(store: Any, run: dict[str, object], assistant: dict[str, object]) -> None:
    """One conversation reply per run. Extra assistant rows for that run are dropped."""
    messages = getattr(store, "messages", None)
    if not isinstance(messages, dict):
        return
    kept = assistant.get("id")
    run_id = run.get("id")
    extra = [
        key
        for key, row in list(messages.items())
        if isinstance(row, dict)
        and row.get("run_id") == run_id
        and row.get("role") == "assistant"
        and row.get("scope") != "run"
        and key != kept
    ]
    for key in extra:
        messages.pop(key, None)


def _one_text(content: list[dict[str, object]], text: str) -> list[dict[str, object]]:
    """The answer is one text part. Citations and files stay beside it."""
    rest = [part for part in content if not isinstance(part, dict) or part.get("type") != "text"]
    return [{"type": "text", "text": text}, *rest]


def _deltas(store: Any, run: dict[str, object], assistant: dict[str, object]) -> Coalescer:
    """Sends the answer's text to the run's stream as the model writes it."""
    message_id = str(assistant.get("id"))
    return Coalescer(
        lambda text: store._emit(run, "message.delta", {"message_id": message_id, "text": text})
    )


def _keep_written(assistant: dict[str, object], text: str) -> None:
    """Save the part of an answer that was written before the run was stopped."""
    if not text:
        return
    assistant["text"] = text
    assistant["content"] = [{"type": "text", "text": text}]


def _restart_message(
    store: Any, run: dict[str, object], assistant: dict[str, object], alias: str
) -> None:
    store._emit(
        run,
        "message.started",
        {
            "message_id": str(assistant.get("id")),
            "role": "assistant",
            "model_alias": alias,
            "reset": True,
        },
    )


def _emit_repair(store: Any, run: dict[str, object], reason: str) -> None:
    store._emit(
        run,
        "warning",
        {"code": "repair", "message": f"The step was sent back for another try ({reason})."},
    )


def _show_reasoning(definition: dict[str, object] | None) -> bool:
    output = definition.get("output") if isinstance(definition, dict) else None
    if not isinstance(output, dict):
        return False
    return output.get("show_reasoning") is True or output.get("showReasoning") is True


def _emit_reasoning(
    store: Any,
    run: dict[str, object],
    assistant: dict[str, object],
    definition: dict[str, object] | None,
    turn: dict[str, object],
) -> None:
    if not _show_reasoning(definition):
        return
    text = turn.get("reasoning")
    if not isinstance(text, str) or not text.strip():
        return
    assistant["reasoning"] = text.strip()
    store._emit(
        run,
        "reasoning.delta",
        {"message_id": str(assistant.get("id") or ""), "text": text.strip()},
    )


async def _followups(
    store: Any,
    run: dict[str, object],
    definition: dict[str, object] | None,
    user_text: str,
    answer: str,
) -> list[str]:
    from ar_domain.loop.followups import suggest_followups  # noqa: PLC0415

    return await suggest_followups(store, run, definition, user_text, answer)


def _finish(
    store: Any,
    run: dict[str, object],
    assistant: dict[str, object],
    answer: str,
    previews: list[dict[str, object]],
    *,
    followups: list[str] | None = None,
) -> None:
    assistant["text"] = answer
    content = [*_with_trace(store, answer, run), *_artifact_parts(store, previews)]
    content = _one_text(content, answer)
    keep_one_reply(store, run, assistant)
    prompts = [item for item in (followups or []) if item.strip()]
    if prompts:
        content.append({"type": "followups", "prompts": prompts})
    assistant["content"] = content
    assistant["retrieval"] = run.get("retrieval")
    assistant["loaded_skill"] = run.get("loaded_skill")
    assistant["tool_calls"] = previews
    assistant["status"] = "completed"
    run["status"] = "completed"
    run["ended_at"] = utcnow()
    run["result_summary"] = answer[:8000]
    usage = run.get("usage")
    if not isinstance(usage, dict) or "cost_micros" not in usage:
        from ar_domain.models.request import estimate_text_tokens  # noqa: PLC0415

        usage = {
            "tokens_in": 0,
            "tokens_out": estimate_text_tokens(answer),
            "cost_micros": 0,
            "steps": 1,
            "usage_source": "estimated",
        }
        run["usage"] = usage
    conversation = store.conversations.get(run.get("conversation_id"))
    # A called agent's run ends inside its caller's turn, which still has the conversation.
    if isinstance(conversation, dict) and run.get("parent_run_id") is None:
        conversation["active_run_id"] = None
    assistant_id = assistant.get("id")
    from ar_domain.loop.planning import end_tool_plan  # noqa: PLC0415

    end_tool_plan(store, run, "done")
    _emit_trace(store, run, assistant_id)
    for part in content:
        cited = part.get("citation") if part.get("type") == "citation_ref" else None
        if isinstance(cited, dict) and cited.get("source_kind") == "document":
            store._emit(run, "citation.added", {"message_id": str(assistant_id), "citation": cited})
    stored = run.get("usage")
    emitted = (
        stored
        if isinstance(stored, dict)
        else {"tokens_in": 0, "tokens_out": 0, "usage_source": "unknown"}
    )
    completed: dict[str, object] = {"message_id": str(assistant_id), "text": answer}
    answered = assistant.get("answered_model") or run.get("answered_model")
    if isinstance(answered, str) and answered:
        completed["answered_model"] = answered
    store._emit(run, "message.completed", completed)
    store._emit(run, "run.completed", {"final_message_id": str(assistant_id), "usage": emitted})
    callback = run.get("callback_url")
    callbacks = getattr(store, "callbacks", None)
    if isinstance(callback, str) and callback and isinstance(callbacks, list):
        queued: dict[str, object] = {
            "url": callback,
            "run_id": str(run.get("id")),
            "status": "completed",
            "text": answer,
        }
        callbacks.append(queued)
        if getattr(store, "send_callbacks", False):
            from ar_domain.runs.callbacks import deliver_callback  # noqa: PLC0415

            deliver_callback(store, queued)


def _made_before_stop(previews: list[dict[str, object]]) -> list[str]:
    """One line for each tool call that succeeded: the tool, and the files it stored.

    Only what the previews hold is used, so the list says nothing the run did not do.
    """
    lines: list[str] = []
    for preview in previews:
        presentation = preview.get("presentation")
        shown = presentation if isinstance(presentation, dict) else {}
        if shown.get("kind") == "agents":
            # A call to other agents is done agent by agent: one that finished did its
            # work even when another in the same call did not.
            called = shown.get("agents")
            lines.extend(
                f"- {item.get('agent') or 'An agent'} finished the work it was given; its "
                "answer is kept with this reply."
                for item in (called if isinstance(called, list) else [])
                if isinstance(item, dict) and item.get("status") == "completed"
            )
            continue
        if preview.get("status") != "succeeded":
            continue
        title = shown.get("title")
        label = title.strip() if isinstance(title, str) and title.strip() else ""
        label = label or str(preview.get("qualified_name") or "").strip() or "a tool call"
        listed = shown.get("files")
        names = [
            str(item.get("name")).strip()
            for item in (listed if isinstance(listed, list) else [])
            if isinstance(item, dict) and str(item.get("name") or "").strip()
        ]
        lines.append(f"- {label}: {', '.join(names)}" if names else f"- {label}")
    return lines


def budget_stop_text(limit: str, previews: list[dict[str, object]] | None) -> str:
    """What a reply says when a limit stopped its run.

    The first sentence names the limit. When the tool calls of the run are known, the
    reply goes on to list the ones that succeeded and their files, or says that none
    had, and then what the reader can do. No model is asked.
    """
    text = f"Stopped because the {limit.replace('_', ' ')} limit was reached."
    if previews is None:
        return text
    made = _made_before_stop(previews)
    if not made:
        return (
            f"{text}\n\nNothing was finished before the limit. Ask for a smaller piece of "
            "the work, or ask an administrator to raise this limit in the agent's settings."
        )
    return (
        f"{text}\n\nDone before the limit:\n"
        + "\n".join(made)
        + "\n\nAny files these made are attached. Ask again for what is missing, or ask "
        "an administrator to raise this limit in the agent's settings."
    )


def _stop_budget(
    store: Any,
    run: dict[str, object],
    assistant: dict[str, object],
    limit: str,
    previews: list[dict[str, object]] | None = None,
) -> None:
    """End a run that reached a limit, and keep what it had already made.

    Every limit stops a run here: steps, tokens, cost, the clock and tool calls, in the
    loop that runs in one process and in the one a worker runs a step at a time.
    ``previews`` are the run's tool calls so far. The reply carries the file and image
    parts of the ones that succeeded, as a finished reply would, and its text says what
    was done and which limit stopped the run. A caller with no tool calls to report
    passes none and gets the one sentence.
    """
    made = [item for item in previews if isinstance(item, dict)] if previews is not None else None
    text = budget_stop_text(limit, made)
    assistant["text"] = text
    assistant["content"] = [{"type": "text", "text": text}, *_artifact_parts(store, made or [])]
    if made is not None:
        assistant["tool_calls"] = made
    assistant["status"] = "completed"
    run["status"] = "budget_exceeded"
    run["ended_at"] = utcnow()
    run["result_summary"] = text[:8000]
    conversation = store.conversations.get(run.get("conversation_id"))
    # A called agent's run ends inside its caller's turn, which still has the conversation.
    if isinstance(conversation, dict) and run.get("parent_run_id") is None:
        conversation["active_run_id"] = None
    # A reader of the stream gets the text of the reply before the event that ends it.
    store._emit(run, "message.completed", {"message_id": str(assistant.get("id")), "text": text})
    store._emit(run, "run.budget_exceeded", {"limit": limit})
    _audit(
        store, run, "run.budget_exceeded", str(run.get("id")), {"limit": limit}, outcome="failure"
    )


def _tell_schema(messages: list[dict[str, object]], schema: dict[str, object] | None) -> None:
    """Make sure the model has been told the schema its final answer must match.

    The prompt carries the agent's own output schema. A schema the caller asked for on
    this turn is not in it, so it is added here, once.
    """
    if not schema:
        return
    from ar_domain.prompts.assembler import schema_block  # noqa: PLC0415

    block = schema_block(schema)
    if any(block in str(message.get("content") or "") for message in messages):
        return
    messages.append({"role": "system", "content": block})


def _schema_retry(problem: str, schema: dict[str, object]) -> str:
    """What the model is told when its final answer does not match the schema."""
    from ar_domain.prompts.assembler import schema_block  # noqa: PLC0415

    return (
        f"That was not valid JSON for the required schema: {problem}. "
        "Your final answer is one JSON object and nothing else: no prose, no code fence, "
        f"and not a tool call written as text. {schema_block(schema)}"
    )


def _stop_error(
    store: Any,
    run: dict[str, object],
    assistant: dict[str, object],
    text: str,
    *,
    code: str = "model_error",
) -> None:
    fail_run(store, run, code=code, message=text, assistant=assistant)


_UNEXPECTED = "Something went wrong while working on this. The run was stopped."


def fail_unexpected(store: Any, run_id: object, exc: BaseException) -> bool:
    """End a run that an unexpected error left working. Return whether it was ended.

    The log carries the error type and where it was raised, never the message:
    an exception text can hold prompt or tool content.
    """
    from ar_common.logging import get_logger  # noqa: PLC0415
    from ar_domain.conversations.logic import run_is_working  # noqa: PLC0415
    from ar_domain.tools.logic import raised_at  # noqa: PLC0415

    get_logger(__name__).error(
        "run_failed_unexpectedly",
        run_id=str(run_id),
        error_type=type(exc).__name__,
        where=raised_at(exc),
    )
    run = store.runs.get(run_id)
    if not isinstance(run, dict) or not run_is_working(str(run.get("status"))):
        return False
    assistant = store.messages.get(run.get("assistant_message_id"))
    if not isinstance(assistant, dict):
        return False
    _stop_error(store, run, assistant, _UNEXPECTED, code="internal_error")
    return True


def _audit(
    store: Any,
    run: dict[str, object],
    action: str,
    target_id: str,
    detail: dict[str, object],
    *,
    outcome: str = "success",
) -> None:
    store.audit_log.append(
        {
            "tenant_id": str(run.get("tenant_id")),
            "actor_id": str(run.get("user_id")),
            "action": action,
            "target_type": "run",
            "target_id": target_id,
            "detail": detail,
            "outcome": outcome,
            "at": utcnow().isoformat(),
        }
    )

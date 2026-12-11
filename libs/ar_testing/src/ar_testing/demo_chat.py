"""The browser tests' chat scenarios for the stand-in model (M38a-T03).

The demo tenant's ``reasoning`` alias points at the stand-in, which answers the browser
specs' turns from this script set: a scenario for each answer and tool flow a spec expects.
A turn that matches nothing falls through to the stand-in's own default (an echo and the
``/tool <name> <json>`` command), so a spec that reads a plain answer still exercises a
real model call.

Each tool flow is two rules. The first ends the turn once the tool has run — it is guarded
on that tool's name (``last_tool_result.tool``), which the agent loop carries as the
``server__tool`` model name — so it never fires before the tool and never re-fires the
trigger. The second asks for the tool call. The answer rules come first because the first
matching script wins.
"""

from __future__ import annotations

import json

from ar_domain.sandboxes.runtime import chart_command

DEMO_CHAT_SET = "demo-chat"

# The builder's system prompt carries this phrase; a turn that has it is an agent draft.
_BUILDER_SYSTEM = "agent definition for Cura Works"
# The setup suggestion's system prompt carries this one.
_SUGGEST_SYSTEM = "You choose the tools for an agent on Cura Works"


def _agent_definition(instructions: str) -> str:
    """A valid agent definition the builder's model returns, as JSON text."""
    return json.dumps(
        {
            "persona": {"display_name": "Vendor reviewer", "greeting": "Send me the report."},
            "instructions": instructions,
            "starter_prompts": ["Review this report", "What is missing?"],
            "model": {"alias": "reasoning"},
            "tools": ["documents.read", "documents.search"],
        }
    )


# A tool name as the agent loop sends it to the model: the qualified name with "." -> "__".
_TICKET = "tickets__create_ticket"
_ORDERS = "warehouse__run_query"
_CREATE_PET = "petstore__create_pet"
_DELETE_PET = "petstore__delete_pet"
_CHART = "general__shell"
_LOAD_SKILL = "skills__load"
_CREATE_DOCUMENT = "documents__create"
# What the research lead and the writer are asked in the browser specs.
_RESEARCH = "launch notes and the rollout plan"
_BRIEF = "one-page brand brief"
_BRIEF_BODY = "One-page brief. The name stays in sentence case."


def _answer(trigger: str, tool: str, text: str) -> dict[str, object]:
    """End the turn after ``tool`` has run on a ``trigger`` message."""
    return {
        "match": {"contains": trigger, "last_tool_result": {"tool": tool}},
        "respond": {"text": text},
    }


def _call(trigger: str, tool: str, arguments: dict[str, object]) -> dict[str, object]:
    """Ask for one tool call when the message contains ``trigger``."""
    return {
        "match": {"contains": trigger},
        "respond": {"tool_calls": [{"name": tool, "arguments": arguments}]},
    }


DEMO_CHAT: list[dict[str, object]] = [
    # A `/tool <name> {json}` command: the stand-in's own default issues the call. Once it
    # has run, end the turn here so the default does not re-issue it every round.
    {
        "match": {"regex": "^/tool ", "last_tool_result": {}},
        "respond": {"text": "The tool ran."},
    },
    # A deliberately slow answer, so the chat shows its Stop control before the turn ends.
    {
        "match": {"contains": "answer slowly"},
        "respond": {"text": "I am answering slowly, one step at a time.", "delay_ms": 3000},
    },
    # Answers that end each tool flow (guarded on the tool, so they never re-trigger).
    _answer("File a ticket", _TICKET, "I filed that ticket for you."),
    _answer("orders are in the warehouse", _ORDERS, "I counted the orders in the warehouse."),
    _answer("Create a pet", _CREATE_PET, "The pet is created."),
    _answer("Delete pet", _DELETE_PET, "The pet is deleted."),
    _answer("chart revenue by month", _CHART, "Here is the revenue chart you asked for."),
    # The desk agent's and analyst's tool calls.
    _call("File a ticket", _TICKET, {"title": "Printer on floor 3 is jammed"}),
    _call("orders are in the warehouse", _ORDERS, {"sql": "SELECT count(*) FROM public.orders"}),
    _call("Create a pet", _CREATE_PET, {"body": {"name": "Fido"}}),
    _call("Delete pet", _DELETE_PET, {"petId": 1}),
    _call(
        "chart revenue by month",
        _CHART,
        {"command": chart_command(), "timeout_s": 60},
    ),
    # When a recalled memory asks for bullet points, the model answers in bullet points.
    {
        "match": {"system_contains": "bullet points"},
        "respond": {"text": "- I kept this in bullet points because you asked me to."},
    },
    # The librarian answers from the knowledge base with a citation (M38a-T02c: the grounded
    # answer is written by the model, which cites the passage it used).
    {
        "match": {"contains": "visitor desk"},
        "respond": {"text": "The visitor desk opens at 08:30 [1]."},
    },
    # The research lead's own turn (M38a-T04a): it asks for two researchers at once, then
    # merges what they found. The phrase is in the lead's message and in neither task, so a
    # child never matches these two rules.
    {
        "match": {"contains": _RESEARCH, "last_tool_result": {"tool": "agents_parallel"}},
        "respond": {
            "text": "Merged findings.\n\nThe release is on track and the checklist is "
            "complete. We start with the pilot team, then the rest of the workspace."
        },
    },
    {
        "match": {"contains": _RESEARCH},
        "respond": {
            "tool_calls": [
                {
                    "name": "agents_parallel",
                    "arguments": {
                        "calls": [
                            {
                                "agent": "researcher",
                                "task": "Research the launch notes and report whether the "
                                "release is on track.",
                            },
                            {
                                "agent": "researcher",
                                "task": "Research the rollout plan and say which team goes first.",
                            },
                        ]
                    },
                }
            ]
        },
    },
    # The writer's turn (M38a-T04a): load the skill, write the document, say what was written.
    _answer(
        _BRIEF,
        _CREATE_DOCUMENT,
        "Wrote brand-brief.docx using the brand-guidelines skill.\n\n" + _BRIEF_BODY,
    ),
    {
        "match": {"contains": _BRIEF, "last_tool_result": {"tool": _LOAD_SKILL}},
        "respond": {
            "tool_calls": [
                {
                    "name": _CREATE_DOCUMENT,
                    "arguments": {
                        "format": "docx",
                        "template": "brief",
                        "title": "Brand brief",
                        "fileName": "brand-brief.docx",
                        "sections": [{"heading": "Brief", "paragraphs": [_BRIEF_BODY]}],
                    },
                }
            ]
        },
    },
    _call(_BRIEF, _LOAD_SKILL, {"skill": "brand-guidelines"}),
    # Each researcher runs the agent loop and answers from the stand-in (M38a-T02c: a
    # delegated child is no longer a canned string).
    {
        "match": {"contains": "launch notes"},
        "respond": {"text": "The release is on track and the checklist is complete."},
    },
    {
        "match": {"contains": "rollout plan"},
        "respond": {"text": "We start with the pilot team, then the rest of the workspace."},
    },
    # The builder drafts an agent definition with the model (M38a-T02d). A request that
    # revises the draft to ask for the report name is answered with that in its instructions;
    # anything else about the vendor report gets the general draft. A request that matches
    # neither falls through to the echo, which is not JSON — so the builder reports it.
    # A setup suggestion for a vendor-report reviewer: two document tools, one with a name
    # the workspace does not have (which the check drops), and one thing it cannot do.
    {
        "match": {"system_contains": _SUGGEST_SYSTEM, "contains": "vendor"},
        "respond": {
            "text": json.dumps(
                {
                    "tools": [
                        {"name": "documents.read", "reason": "Read the vendor report."},
                        {"name": "documents.search", "reason": "Find the relevant clauses."},
                        {"name": "documents.teleport", "reason": "Not a real tool."},
                    ],
                    "skills": [],
                    "collections": [],
                    "missing": ["Sending the findings to the vendor by post."],
                }
            )
        },
    },
    {
        "match": {"system_contains": _BUILDER_SYSTEM, "contains": "report name"},
        "respond": {
            "text": _agent_definition(
                "First ask for the report name, then review the quarterly vendor report "
                "and flag the gaps."
            )
        },
    },
    {
        "match": {"system_contains": _BUILDER_SYSTEM, "contains": "quarterly vendor"},
        "respond": {
            "text": _agent_definition("Review the quarterly vendor report and flag the gaps.")
        },
    },
]

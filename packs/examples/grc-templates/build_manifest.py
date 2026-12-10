"""Write manifest.json from the pack's source files.

Run from the repository root: ``uv run python packs/examples/grc-templates/build_manifest.py``.
Each template's instructions are kept as Markdown so they can be read and reviewed; the
rules every template shares are in ``instructions/_shared.md``. The manifest is what is
installed.
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).parent
SHARED = (HERE / "instructions" / "_shared.md").read_text(encoding="utf-8")

# Reading and comparing documents is all a template needs. It edits nothing and calls
# nothing outside the workspace.
TOOLS = [
    {"server": "knowledge", "include": ["search", "get_document", "list_collections"]},
    {"server": "documents", "include": ["list", "search", "read", "outline", "diff"]},
]
BUDGET = {
    "maxSteps": 10,
    "maxTokens": 200000,
    "maxWallClockS": 300,
    "maxToolCalls": 12,
    "maxParallelToolCalls": 2,
}

# slug, name, description, greeting, starter prompts.
TEMPLATES: list[tuple[str, str, str, str, list[str]]] = [
    (
        "grc-document-analyst",
        "GRC document analyst",
        "Answers questions about policies, standards, evidence, incidents and vendor "
        "documents, with citations, and keeps requirements apart from evidence.",
        "Ask me about the policies and records you have shared.",
        [
            "Summarise this policy",
            "What does this policy require, and by when?",
            "Which documents are drafts and not yet in force?",
        ],
    ),
    (
        "grc-gap-analysis",
        "Gap analysis",
        "Checks your documents against a framework, standard, regulation or policy and "
        "lists where the evidence falls short.",
        "Tell me what to check against, and share the documents to check.",
        [
            "Check our policies against ISO 27001 Annex A access control",
            "Where are we missing evidence for this standard?",
        ],
    ),
    (
        "grc-policy-comparison",
        "Policy comparison",
        "Compares two versions of a policy, standard or contract requirement by requirement "
        "and says what became stricter, looser, new or removed.",
        "Share the two versions you want compared.",
        ["Compare the current and the proposed version", "What changed in the wording?"],
    ),
    (
        "grc-obligations-register",
        "Obligations register",
        "Turns regulations, standards, contracts and policies into a register of "
        "obligations: who must do what, by when, and what record shows it.",
        "Share the regulation, contract or policy to read.",
        ["List every obligation in this document", "Which obligations have a deadline?"],
    ),
    (
        "grc-vendor-review",
        "Vendor review",
        "Reviews a vendor or third party from its assessment, certificates and contract "
        "against your own third-party policy.",
        "Share the vendor's documents and your third-party policy.",
        ["Can we approve this vendor?", "Which findings are still open?"],
    ),
    (
        "grc-incident-review",
        "Incident review",
        "Reviews an incident from its records: timeline, root cause, the control that "
        "failed, and whether the response met your policies.",
        "Share the incident report and the policies that apply.",
        ["Give me the timeline of this incident", "Did we meet our notification deadline?"],
    ),
    (
        "grc-audit-evidence-check",
        "Audit evidence check",
        "Checks whether the evidence offered for a control shows that it operated as "
        "described, and lists what is still missing.",
        "Share the control description and the evidence offered.",
        ["Is this evidence enough for the control?", "Which samples are missing?"],
    ),
]


def _instructions(slug: str) -> str:
    own = (HERE / "instructions" / f"{slug.removeprefix('grc-')}.md").read_text(encoding="utf-8")
    return f"{own.strip()}\n\n{SHARED.strip()}\n"


def _agent(slug: str, name: str, description: str, greeting: str, prompts: list[str]) -> dict:
    return {
        "kind": "Agent",
        "metadata": {
            "slug": slug,
            "name": name,
            "description": description,
            # Installed published and shared, for people to copy; never run itself.
            "template": True,
        },
        "spec": {
            "persona": {"displayName": name, "greeting": greeting},
            "instructions": _instructions(slug),
            "starterPrompts": prompts,
            "tools": TOOLS,
            "knowledge": {"autoRetrieve": True},
            "budget": BUDGET,
        },
    }


def manifest() -> dict[str, object]:
    """The content pack as it is installed."""
    return {
        "apiVersion": "agentic-runtime.dev/v1",
        "kind": "ContentPack",
        "metadata": {
            "id": "grc_templates",
            "version": "1.0.0",
            "name": "GRC agent templates",
            "minPlatform": "1.0.0",
        },
        "spec": {"resources": [_agent(*item) for item in TEMPLATES]},
    }


def render() -> str:
    return json.dumps(manifest(), indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    (HERE / "manifest.json").write_text(render(), encoding="utf-8")

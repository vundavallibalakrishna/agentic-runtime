"""The GRC templates pack installs seven templates, ready for anyone to copy."""

from __future__ import annotations

import importlib.util
import uuid
from pathlib import Path
from typing import Any

import orjson

from ar_contracts.definitions import ContentPack
from ar_domain.agents.access import Actor
from ar_domain.agents.packs import PackService
from ar_domain.agents.service import AgentLifecycle
from ar_domain.agents.validation import schema_errors
from ar_domain.demo_ids import demo_id
from ar_domain.identity.permissions import PERMISSION_KEYS
from ar_domain.tools.seed_tools import shipped_tools
from ar_testing.demo import demo_store

PACK = Path(__file__).resolve().parents[1]


def _manifest() -> dict[str, Any]:
    return orjson.loads((PACK / "manifest.json").read_bytes())  # type: ignore[no-any-return]


def _admin() -> Actor:
    return Actor(demo_id("tenant"), demo_id("admin"), PERMISSION_KEYS, display_name="Dev Admin")


def test_the_manifest_is_what_the_source_files_build() -> None:
    spec = importlib.util.spec_from_file_location("build_manifest", PACK / "build_manifest.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert (PACK / "manifest.json").read_text(encoding="utf-8") == module.render()


def test_the_manifest_is_a_content_pack_the_boot_loader_does_not_pick_up() -> None:
    parsed = ContentPack.model_validate(_manifest())
    assert parsed.metadata.id == "grc_templates"
    assert PACK not in {path.parent for path in PACK.parents[1].glob("*/manifest.json")}


def test_every_template_is_a_valid_agent_granted_only_reading_tools() -> None:
    shipped = set(shipped_tools())
    for resource in _manifest()["spec"]["resources"]:
        assert resource["metadata"]["template"] is True
        assert resource["metadata"]["description"]
        normalised, issues = schema_errors(resource["spec"])
        assert normalised is not None, (resource["metadata"]["slug"], issues)
        granted = {
            f"{binding['server']}.{name}"
            for binding in resource["spec"]["tools"]
            for name in binding["include"]
        }
        assert granted <= shipped
        # A template reads and compares. It is given nothing that edits or calls out.
        assert not granted & {"documents.edit", "documents.create", "general.http"}
        # It names no collection of anyone's workspace: the person points it at theirs.
        assert not resource["spec"].get("knowledge", {}).get("collections")


def test_installing_brings_seven_templates_anyone_can_copy() -> None:
    store = demo_store()
    done = PackService(store).install(_admin(), _manifest(), signature=None, key_id=None)
    assert done["status"] == "installed"

    templates = AgentLifecycle(store).list_agents(_admin(), template=True)
    assert len(templates) == 7
    assert all(row["description"] for row in templates)
    rows = [row for row in store.agents.values() if row.get("is_template")]
    assert {(row["status"], row["visibility"]) for row in rows} == {("published", "tenant")}

    gap = next(row for row in rows if row["slug"] == "grc-gap-analysis")
    copy = AgentLifecycle(store).duplicate(
        _admin(), gap["id"], slug="our-iso-gaps", name="Our ISO gaps"
    )
    mine = store.agents[uuid.UUID(str(copy["id"]))]
    assert mine["is_template"] is False
    definition = store.versions[mine["draft_version_id"]]["definition"]
    assert "Evidence found" in str(definition["instructions"])

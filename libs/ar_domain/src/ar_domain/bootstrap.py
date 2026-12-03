"""Single-tenant bootstrap. ``python -m ar_domain.bootstrap``.

Creates the plans and system roles, one tenant, its first tenant admin, and the two
agents every tenant has (the assistant and the builder). When the install names a model
endpoint (``AR_BOOTSTRAP_MODEL_BASE_URL``) it also connects that endpoint for the tenant,
so the admin can chat at first sign-in; otherwise the admin adds a model in the product.
It creates no example data. Running it again changes nothing.

Spec: docs/00-overview/deployment-modes.md, docs/03-specs/02-identity-tenancy.md §4.
"""

import asyncio
import os
import sys
import uuid
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from sqlalchemy.ext.asyncio import AsyncSession

from ar_common.database_roles import assert_installed_database_secrets
from ar_domain.db.engine import app_database_url, get_engine, owner_database_url
from ar_domain.db.registry import import_models
from ar_domain.identity.seed import apply_catalogue, ensure_admin

if TYPE_CHECKING:
    from collections.abc import Mapping


async def bootstrap(
    *,
    slug: str | None = None,
    name: str | None = None,
    admin_email: str | None = None,
    admin_name: str | None = None,
    admin_password: str | None = None,
    second_email: str | None = None,
    second_name: str | None = None,
    second_password: str | None = None,
    second_role: str | None = None,
    reset_password: bool = False,
) -> str:
    """Ensure a tenant and its admin user exist. Returns the tenant slug.

    ``admin_password`` is the password a new admin signs in with: sign-in is in-app and the
    password is stored as an argon2id hash on the user row. An admin who already exists keeps
    theirs unless ``reset_password`` is set.
    """
    check_bootstrap_secrets()
    tenant_slug = slug or os.environ.get("AR_BOOTSTRAP_TENANT_SLUG") or "default"
    tenant_name = name or os.environ.get("AR_BOOTSTRAP_TENANT_NAME") or "Default"
    email = admin_email or os.environ.get("AR_BOOTSTRAP_ADMIN_EMAIL") or ""
    admin_name = admin_name or os.environ.get("AR_BOOTSTRAP_ADMIN_NAME") or None
    if admin_password is None:
        admin_password = os.environ.get("AR_BOOTSTRAP_ADMIN_PASSWORD") or None
    if "@" not in email:
        raise SystemExit("AR_BOOTSTRAP_ADMIN_EMAIL is required: the address of the first admin")
    import_models()
    engine = get_engine(owner_database_url())
    async with AsyncSession(engine, expire_on_commit=False) as session, session.begin():
        await apply_catalogue(session)
        await ensure_admin(
            session,
            slug=tenant_slug,
            name=tenant_name,
            email=email,
            display_name=admin_name,
            password=admin_password,
            reset_password=reset_password,
        )
        await _second_user(
            session,
            slug=tenant_slug,
            name=tenant_name,
            email=second_email,
            display_name=second_name,
            password=second_password,
            role_key=second_role,
            reset_password=reset_password,
        )
    await provision_defaults(tenant_slug, email)
    return tenant_slug


async def provision_defaults(tenant_slug: str, owner_email: str) -> None:
    """Write the tenant's default agents and the tool catalogue to the database.

    This goes through the same store a process uses, so the rows are the ones a process
    then loads. ``owner_email`` names a real user of the tenant, recorded as the author of each
    agent's first version; the agents themselves have no owner. Running it again changes nothing.
    """
    from ar_domain.agents.service import AgentLifecycle  # noqa: PLC0415
    from ar_domain.chat.service import ChatService  # noqa: PLC0415
    from ar_domain.durable.bind import bind_store  # noqa: PLC0415
    from ar_domain.durable.flush import flush_store  # noqa: PLC0415

    # The bootstrap writes the tenant's defaults through the same store a process uses, which
    # the read-model guard refuses in staging and production unless the caller is the declared
    # bootstrap writer. The bootstrap is that writer, so it declares itself here; otherwise a
    # by-hand staging seed stops at this step unless the operator knows AR_BOOTSTRAP_WRITER
    # (which, until now, only the Helm job set).
    previous_writer = os.environ.get("AR_BOOTSTRAP_WRITER")
    os.environ["AR_BOOTSTRAP_WRITER"] = "1"
    try:
        store = ChatService()
        binding = await bind_store(store, app_database_url(), tenant_slug=tenant_slug)
        if binding is None:
            raise SystemExit("The database stopped answering before the default agents were made.")
        try:
            owner = binding.users[owner_email.strip().lower()]
            AgentLifecycle(store).ensure_builtins(binding.tenant_id, owner)
            await flush_store(store)
            await connect_model(store, binding.tenant_id, os.environ)
        finally:
            if store.durable_engine is not None:
                await store.durable_engine.dispose()
    finally:
        if previous_writer is None:
            os.environ.pop("AR_BOOTSTRAP_WRITER", None)
        else:
            os.environ["AR_BOOTSTRAP_WRITER"] = previous_writer


async def connect_model(store: Any, tenant_id: uuid.UUID, env: Mapping[str, str]) -> bool:
    """Connect the model endpoint the install names, when the tenant has none yet.

    The install's environment gives the endpoint, its key and which models to use:

    * ``AR_BOOTSTRAP_MODEL_BASE_URL``: the endpoint. Empty means this step does nothing.
    * ``AR_BOOTSTRAP_MODEL_API_KEY``: its key, stored encrypted for the tenant.
    * ``AR_BOOTSTRAP_MODEL_CHAT``: the model that answers. Aliases ``reasoning`` and ``fast``.
    * ``AR_BOOTSTRAP_MODEL_EMBED``: optional embedding model. Alias ``embed``.
    * ``AR_BOOTSTRAP_MODEL_EMBED_DIMENSIONS``: optional vector length to ask for.
    * ``AR_BOOTSTRAP_MODEL_MAX_TOKENS``: optional; the most tokens one reply may be.
    * ``AR_BOOTSTRAP_MODEL_PROVIDER_NAME`` and ``_KIND``: optional; the name defaults to the
      endpoint's host and the kind to ``openai_compatible``.

    It writes through the store and registry the Models screen uses, so the rows, the
    encrypted key and the audit records are the ones that screen would make. A tenant that
    already has a provider is left alone: the admin's own set-up is never overwritten.
    """
    from ar_domain.models.registry import save_alias, save_model, save_provider  # noqa: PLC0415

    base_url = env.get("AR_BOOTSTRAP_MODEL_BASE_URL", "").strip()
    if not base_url or store.list_providers(tenant_id):
        return False
    chat_model = env.get("AR_BOOTSTRAP_MODEL_CHAT", "").strip()
    if not chat_model:
        raise SystemExit(
            "AR_BOOTSTRAP_MODEL_CHAT is required with AR_BOOTSTRAP_MODEL_BASE_URL: "
            "the id of the model that answers"
        )
    api_key = env.get("AR_BOOTSTRAP_MODEL_API_KEY", "").strip() or None
    name = env.get("AR_BOOTSTRAP_MODEL_PROVIDER_NAME", "").strip() or (
        urlsplit(base_url).hostname or base_url
    )
    kind = env.get("AR_BOOTSTRAP_MODEL_PROVIDER_KIND", "").strip() or "openai_compatible"
    engine, actor_id = store.durable_engine, "bootstrap"
    provider = store.create_provider(
        tenant_id, name, kind, base_url, platform=False, api_key=api_key
    )
    provider_id = uuid.UUID(str(provider["id"]))
    await save_provider(
        engine,
        store.providers[provider_id],
        api_key=api_key,
        actor_id=actor_id,
        actor_type="system",
    )

    async def model(upstream: str, kind: str, dimensions: int | None = None) -> uuid.UUID:
        made = store.create_model(
            tenant_id,
            provider_id,
            upstream,
            upstream,
            kind,
            platform=False,
            embedding_dimensions=dimensions,
        )
        model_id = uuid.UUID(str(made["id"]))
        # The store's own row carries the tenant; what create returns is the public view.
        await save_model(engine, store.models[model_id], actor_id=actor_id, actor_type="system")
        return model_id

    chat = await model(chat_model, "chat")
    wanted = [("reasoning", "chat", chat), ("fast", "chat", chat)]
    embed_model = env.get("AR_BOOTSTRAP_MODEL_EMBED", "").strip()
    if embed_model:
        dimensions = env.get("AR_BOOTSTRAP_MODEL_EMBED_DIMENSIONS", "").strip()
        embed = await model(embed_model, "embedding", int(dimensions) if dimensions else None)
        wanted.append(("embed", "embedding", embed))
    params = _chat_params(env)
    for alias, alias_kind, model_id in wanted:
        made = store.create_alias(
            tenant_id,
            alias,
            alias_kind,
            model_id,
            platform=False,
            default_params=params if alias_kind == "chat" else None,
        )
        row = store.aliases[uuid.UUID(str(made["id"]))]
        await save_alias(engine, row, actor_id=actor_id, actor_type="system")
    return True


def _chat_params(env: Mapping[str, str]) -> dict[str, object] | None:
    """What the chat aliases send when a caller names no value, when the install sets one.

    ``AR_BOOTSTRAP_MODEL_MAX_TOKENS`` is the most tokens one reply may be. A model that
    reasons before it answers spends that allowance on the reasoning first; with a small
    default the allowance runs out there and the reasoning is all that comes back. Unset
    leaves the alias with the product's defaults.
    """
    from ar_domain.models.aliases import default_params  # noqa: PLC0415

    raw = env.get("AR_BOOTSTRAP_MODEL_MAX_TOKENS", "").strip()
    if not raw:
        return None
    try:
        limit = int(raw)
    except ValueError:
        limit = 0
    if limit <= 0:
        raise SystemExit("AR_BOOTSTRAP_MODEL_MAX_TOKENS must be a whole number above zero")
    return {**default_params("chat"), "max_tokens": limit}


async def _second_user(
    session: AsyncSession,
    *,
    slug: str,
    name: str,
    email: str | None,
    display_name: str | None,
    password: str | None,
    role_key: str | None,
    reset_password: bool = False,
) -> None:
    """Optional second person. ``AR_SECOND_EMAIL`` turns it on. The role defaults to approver."""
    address = (email if email is not None else os.environ.get("AR_SECOND_EMAIL") or "").strip()
    if not address:
        return
    secret = password if password is not None else os.environ.get("AR_SECOND_PASSWORD") or None
    if not secret:
        raise SystemExit("AR_SECOND_PASSWORD is required when a second user is configured")
    role = (role_key or os.environ.get("AR_SECOND_ROLE") or "approver").strip()
    label = display_name if display_name is not None else os.environ.get("AR_SECOND_NAME") or None
    await ensure_admin(
        session,
        slug=slug,
        name=name,
        email=address,
        display_name=label,
        password=secret,
        role_key=role,
        reset_password=reset_password,
    )


def check_bootstrap_secrets() -> None:
    """Staging and production refuse placeholder role passwords before bootstrap connects."""
    assert_installed_database_secrets(os.environ.get("AR_ENV", "dev"), app_database_url())


def main(argv: list[str] | None = None) -> None:
    """Console entry. ``--if-configured`` does nothing when the install names no first admin.

    The install's start-up runs it that way on every start, so an install that makes its
    tenant by hand (``scripts/seed_tenant.py``) is not stopped by an empty setting.
    """
    arguments = sys.argv[1:] if argv is None else argv
    if "--if-configured" in arguments and not os.environ.get("AR_BOOTSTRAP_ADMIN_EMAIL"):
        sys.stdout.write("AR_BOOTSTRAP_ADMIN_EMAIL is not set: no tenant is made at start-up.\n")
        return
    slug = asyncio.run(bootstrap())
    sys.stdout.write(f"Tenant {slug} is ready.\n")


if __name__ == "__main__":
    main()

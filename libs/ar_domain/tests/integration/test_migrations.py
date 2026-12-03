"""Alembic history is linear and reversible. Spec: docs/04-data/migrations.md."""

import os
import subprocess

import pytest
from sqlalchemy import text
from sqlalchemy.engine.url import make_url

pytestmark = pytest.mark.integration


def _async_url(postgres_url: str) -> str:
    return postgres_url.replace("postgresql+psycopg", "postgresql+asyncpg", 1)


def _alembic(url: str, *args: str) -> str:
    env = os.environ.copy()
    env["AR_DATABASE_URL"] = url
    completed = subprocess.run(  # noqa: S603
        ["uv", "run", "alembic", "-c", "libs/ar_domain/alembic.ini", *args],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )
    return completed.stdout


@pytest.fixture(scope="module")
def migrated(postgres_url: str) -> str:
    url = _async_url(postgres_url)
    _alembic(url, "upgrade", "head")
    return url


def test_single_head_and_empty_check(migrated: str) -> None:
    heads = [line for line in _alembic(migrated, "heads").splitlines() if line.strip()]
    assert len(heads) == 1
    check = _alembic(migrated, "check")
    assert "No new upgrade operations detected" in check


def test_downgrade_and_upgrade(migrated: str) -> None:
    _alembic(migrated, "downgrade", "base")
    _alembic(migrated, "upgrade", "head")
    heads = [line for line in _alembic(migrated, "heads").splitlines() if line.strip()]
    assert len(heads) == 1


async def test_bootstrap_creates_the_tenant_its_admin_and_two_agents(migrated: str) -> None:
    """A new install gets a tenant, an admin and the two default agents: no model, no example."""
    from ar_common.settings import BaseServiceSettings, set_settings
    from ar_domain.bootstrap import bootstrap
    from ar_domain.db.engine import dispose_engines, get_engine

    os.environ["AR_DATABASE_URL"] = migrated
    os.environ["AR_PG_HOST_PORT"] = str(make_url(migrated).port or 5432)
    set_settings(BaseServiceSettings(_env_file=None))
    for _ in range(2):
        slug = await bootstrap(
            slug="acme", name="Acme", admin_email="Ada@Acme.Example", admin_name="Ada Lovelace"
        )
        assert slug == "acme"
    counts: dict[str, object] = {}
    engine = get_engine(migrated)
    async with engine.connect() as connection:
        for table in (
            "tenants",
            "users",
            "role_assignments",
            "model_providers",
            "conversations",
            "agents",
        ):
            counts[table] = await connection.scalar(text(f"SELECT count(*) FROM {table}"))  # noqa: S608 - fixed names
        person = (
            await connection.execute(
                text(
                    "SELECT t.slug, p.key, u.email, u.display_name, u.status, r.key "
                    "FROM users u JOIN tenants t ON t.id = u.tenant_id "
                    "JOIN plans p ON p.id = t.plan_id "
                    "JOIN role_assignments a ON a.principal_id = u.id "
                    "JOIN roles r ON r.id = a.role_id"
                )
            )
        ).one()
        agents = (
            await connection.execute(
                text(
                    "SELECT a.slug, a.status, a.owner_user_id, u.email, v.state FROM agents a "
                    "JOIN agent_versions v ON v.id = a.published_version_id "
                    "JOIN users u ON u.id = v.created_by ORDER BY a.slug"
                )
            )
        ).all()
        tools = await connection.scalar(
            text("SELECT count(*) FROM tools WHERE tenant_id IS NOT NULL")
        )
    assert counts == {
        "tenants": 1,
        "users": 1,
        "role_assignments": 1,
        "model_providers": 0,
        "conversations": 0,
        "agents": 2,
    }
    assert tuple(person) == (
        "acme",
        "self_hosted",
        "ada@acme.example",
        "Ada Lovelace",
        "active",
        "tenant_admin",
    )
    # The assistant and the builder, published. They ship with the product, so they have no
    # owner; the tenant's own admin is recorded as the author of their first version.
    assert [tuple(row) for row in agents] == [
        ("assistant", "published", None, "ada@acme.example", "published"),
        ("builder", "published", None, "ada@acme.example", "published"),
    ]
    assert tools == 0, "the tool catalogue belongs to no tenant; no fixture tool is written"
    async with engine.begin() as connection:
        await connection.execute(text("DELETE FROM tenants WHERE slug = 'acme'"))
    # The cached engine belongs to this test's event loop; the next test opens its own.
    await engine.dispose()
    dispose_engines()


async def test_bootstrap_connects_the_model_the_install_names_and_keeps_a_changed_password(
    migrated: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With a model endpoint in the environment the tenant can chat at first sign-in."""
    import base64

    from ar_common.settings import BaseServiceSettings, set_settings
    from ar_domain.bootstrap import bootstrap
    from ar_domain.db.engine import dispose_engines, get_engine
    from ar_domain.identity.passwords import verify_password

    key = base64.b64encode(b"k" * 32).decode()
    first, later = "first-one", "another-one"
    monkeypatch.setenv("AR_DATABASE_URL", migrated)
    monkeypatch.setenv("AR_PG_HOST_PORT", str(make_url(migrated).port or 5432))
    monkeypatch.setenv("AR_DB_ENCRYPTION_KEYS", f'{{"k1": "{key}"}}')
    monkeypatch.setenv("AR_DB_ENCRYPTION_ACTIVE_KEY", "k1")
    monkeypatch.setenv("AR_BOOTSTRAP_MODEL_BASE_URL", "https://models.example.com/v1")
    monkeypatch.setenv("AR_BOOTSTRAP_MODEL_API_KEY", "not-a-real-key")
    monkeypatch.setenv("AR_BOOTSTRAP_MODEL_CHAT", "vendor/chat-large")
    monkeypatch.setenv("AR_BOOTSTRAP_MODEL_EMBED", "vendor/embed-small")
    monkeypatch.setenv("AR_BOOTSTRAP_MODEL_EMBED_DIMENSIONS", "1024")
    monkeypatch.setenv("AR_BOOTSTRAP_MODEL_MAX_TOKENS", "12000")
    set_settings(BaseServiceSettings(_env_file=None))
    engine = get_engine(migrated)
    try:
        await bootstrap(
            slug="beta", name="Beta", admin_email="bo@beta.example", admin_password=first
        )
        # A second run, as a redeploy makes, with a different password in the environment.
        await bootstrap(
            slug="beta", name="Beta", admin_email="bo@beta.example", admin_password=later
        )
        async with engine.connect() as connection:
            provider = (
                await connection.execute(
                    text(
                        "SELECT p.name, p.kind, p.base_url, p.api_key_ref_id IS NOT NULL, "
                        "t.slug FROM model_providers p JOIN tenants t ON t.id = p.tenant_id"
                    )
                )
            ).all()
            models = (
                await connection.execute(
                    text(
                        "SELECT m.upstream_model, m.kind, t.slug FROM models m "
                        "JOIN tenants t ON t.id = m.tenant_id ORDER BY m.kind"
                    )
                )
            ).all()
            aliases = (
                await connection.execute(
                    text(
                        "SELECT a.alias, m.upstream_model FROM model_aliases a "
                        "JOIN models m ON m.id = a.primary_model_id "
                        "JOIN tenants t ON t.id = a.tenant_id ORDER BY a.alias"
                    )
                )
            ).all()
            limits = (
                await connection.execute(
                    text(
                        "SELECT alias, default_params->>'max_tokens' FROM model_aliases "
                        "ORDER BY alias"
                    )
                )
            ).all()
            stored = await connection.scalar(text("SELECT count(*) FROM secret_refs"))
            leaked = await connection.scalar(
                text("SELECT count(*) FROM audit_events WHERE detail::text LIKE '%not-a-real%'")
            )
            password_hash = await connection.scalar(
                text("SELECT password_hash FROM users WHERE email = 'bo@beta.example'")
            )
        assert [tuple(row) for row in provider] == [
            (
                "models.example.com",
                "openai_compatible",
                "https://models.example.com/v1",
                True,
                "beta",
            )
        ]
        assert [tuple(row) for row in models] == [
            ("vendor/chat-large", "chat", "beta"),
            ("vendor/embed-small", "embedding", "beta"),
        ]
        assert [tuple(row) for row in aliases] == [
            ("embed", "vendor/embed-small"),
            ("fast", "vendor/chat-large"),
            ("reasoning", "vendor/chat-large"),
        ]
        # The reply allowance is set on the chat aliases and not on the embedding one.
        assert [tuple(row) for row in limits] == [
            ("embed", None),
            ("fast", "12000"),
            ("reasoning", "12000"),
        ]
        assert stored == 1, "the key is stored once, encrypted"
        assert leaked == 0, "the key is not written to the audit log"
        assert verify_password(str(password_hash), first), "a redeploy keeps the password"
        await bootstrap(
            slug="beta",
            name="Beta",
            admin_email="bo@beta.example",
            admin_password=later,
            reset_password=True,
        )
        async with engine.connect() as connection:
            password_hash = await connection.scalar(
                text("SELECT password_hash FROM users WHERE email = 'bo@beta.example'")
            )
        assert verify_password(str(password_hash), later)
    finally:
        # The tenant stays: its audit records are append-only, so it cannot be deleted.
        await engine.dispose()
        dispose_engines()


async def test_seed_is_idempotent(migrated: str) -> None:
    from ar_common.settings import BaseServiceSettings, set_settings
    from ar_domain.db.engine import get_engine
    from ar_domain.seed import apply

    os.environ["AR_DATABASE_URL"] = migrated
    os.environ["AR_PG_HOST_PORT"] = str(make_url(migrated).port or 5432)
    set_settings(BaseServiceSettings(_env_file=None))
    engine = get_engine(migrated)
    async with engine.connect() as connection:
        await connection.execution_options(isolation_level="AUTOCOMMIT")
        await connection.execute(text("SELECT 1"))
    await apply()
    await apply()
    async with engine.connect() as connection:
        plans = await connection.scalar(text("SELECT count(*) FROM plans"))
        roles = await connection.scalar(
            text("SELECT count(*) FROM roles WHERE tenant_id IS NULL AND is_system")
        )
    assert plans is not None and plans >= 4
    assert roles == 7
    async with engine.connect() as connection:
        policies = await connection.scalar(
            text(
                "SELECT count(*) FROM policies "
                "WHERE name = 'Seeded write approval' AND status = 'active'"
            )
        )
        mode = await connection.scalar(
            text(
                "SELECT document->'rules'->0->'approval'->'approvers'->>'mode' "
                "FROM policy_versions WHERE policy_id IN ("
                "SELECT id FROM policies WHERE name = 'Seeded write approval')"
            )
        )
        groups = await connection.scalar(
            text("SELECT count(*) FROM groups WHERE name = 'approvers'")
        )
        members = await connection.scalar(text("SELECT count(*) FROM group_members"))
    assert policies == 1
    assert mode == "users"
    assert groups == 1
    assert members == 1

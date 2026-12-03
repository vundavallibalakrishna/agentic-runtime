"""Revision 0063 moves a routine off the old default budget and leaves a set one alone."""

import os
import subprocess
import uuid

import pytest
from sqlalchemy import text

pytestmark = pytest.mark.integration

_OLD = {
    "max_steps": 8,
    "max_tokens": 8000,
    "max_cost_micros": 0,
    "max_wall_clock_s": 300,
    "max_tool_calls": 4,
    "max_parallel_tool_calls": 1,
}


def _async_url(postgres_url: str) -> str:
    url = postgres_url.replace("postgresql+psycopg", "postgresql+asyncpg", 1)
    return url.replace("postgresql+psycopg2", "postgresql+asyncpg", 1)


@pytest.fixture(scope="module")
def database_url(postgres_url: str) -> str:
    url = _async_url(postgres_url)
    env = os.environ.copy()
    env["AR_DATABASE_URL"] = url
    subprocess.run(
        ["uv", "run", "alembic", "-c", "libs/ar_domain/alembic.ini", "upgrade", "head"],  # noqa: S607
        check=True,
        env=env,
    )
    return url


async def _budgets(engine: object, ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, int]]:
    async with engine.connect() as connection:  # type: ignore[attr-defined]
        rows = await connection.execute(
            text("SELECT id, budget FROM routines WHERE id = ANY(:ids)"), {"ids": ids}
        )
        return {row.id: row.budget for row in rows}

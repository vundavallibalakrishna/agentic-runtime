"""A run is started as another person only by a service account its administrator allowed.

The request's own ``allowOnBehalfOf`` is not enough: any key could send it.
"""

import uuid
from dataclasses import dataclass

import pytest

from ar_api.routers.m2 import _may_act_for
from ar_domain.db.context import Principal

pytestmark = pytest.mark.unit


@dataclass
class _Row:
    status: str = "active"
    allow_on_behalf_of: bool = False


class _Store:
    def __init__(self) -> None:
        self.accounts: dict[uuid.UUID, _Row] = {}
        self.users: dict[uuid.UUID, _Row] = {}

    async def get_service_account(self, key: uuid.UUID) -> _Row | None:
        return self.accounts.get(key)

    async def get_user(self, key: uuid.UUID) -> _Row | None:
        return self.users.get(key)


class _Identity:
    def __init__(self) -> None:
        self.store = _Store()


def _caller(kind: str, key: uuid.UUID) -> Principal:
    return Principal(kind=kind, id=str(key), tenant_id=uuid.uuid4())  # type: ignore[arg-type]


async def test_only_an_allowed_active_account_acts_for_an_active_person() -> None:
    identity = _Identity()
    account, person = uuid.uuid4(), uuid.uuid4()
    identity.store.users[person] = _Row()
    # No account record at all, then one that was not allowed.
    assert not await _may_act_for(identity, _caller("service_account", account), person)
    identity.store.accounts[account] = _Row(allow_on_behalf_of=False)
    assert not await _may_act_for(identity, _caller("service_account", account), person)
    identity.store.accounts[account] = _Row(allow_on_behalf_of=True)
    assert await _may_act_for(identity, _caller("service_account", account), person)
    # A person signed in is never an allowed account, whatever the request says.
    assert not await _may_act_for(identity, _caller("user", account), person)
    # A disabled account, an unknown person, and a suspended person are all refused.
    identity.store.accounts[account] = _Row(status="disabled", allow_on_behalf_of=True)
    assert not await _may_act_for(identity, _caller("service_account", account), person)
    identity.store.accounts[account] = _Row(allow_on_behalf_of=True)
    assert not await _may_act_for(identity, _caller("service_account", account), uuid.uuid4())
    identity.store.users[person] = _Row(status="suspended")
    assert not await _may_act_for(identity, _caller("service_account", account), person)

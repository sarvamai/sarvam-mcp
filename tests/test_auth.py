"""Auth provider tests."""

from __future__ import annotations

import asyncio
import contextvars

import pytest

from sarvam_mcp.auth import StaticKeyProvider, current_auth, set_auth
from sarvam_mcp.auth.context import clear_auth


async def test_static_provider_emits_api_key_header():
    provider = StaticKeyProvider("sk_test_1234")
    headers = await provider.headers()
    assert headers == {"api-subscription-key": "sk_test_1234"}


async def test_static_provider_principal_redacts_secret():
    provider = StaticKeyProvider("sk_test_1234")
    assert provider.principal == "key:****1234"
    assert "test" not in provider.principal


async def test_static_provider_ignores_scope_argument():
    provider = StaticKeyProvider("sk_test_1234")
    base = await provider.headers()
    scoped = await provider.headers(scope="flow:run")
    assert base == scoped


def test_empty_key_rejected():
    with pytest.raises(ValueError):
        StaticKeyProvider("")


def test_current_auth_raises_when_unset():
    clear_auth()
    with pytest.raises(RuntimeError, match="Not authenticated"):
        current_auth()


def test_set_and_get_round_trip():
    provider = StaticKeyProvider("sk_other_key")
    set_auth(provider)
    assert current_auth() is provider


async def test_key_rotation_propagates_across_tasks_and_contexts():
    set_auth(StaticKeyProvider("sk_lifespan"))

    async def rotate():
        set_auth(StaticKeyProvider("sk_rotatedAA"))

    await asyncio.create_task(rotate())
    assert current_auth().principal == "key:****edAA"

    fresh = contextvars.Context()
    assert fresh.run(current_auth).principal == "key:****edAA"

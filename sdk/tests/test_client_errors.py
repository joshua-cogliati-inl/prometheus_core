# This file is part of Prometheus
# https://inl.gov/super-intelligence/prometheus/
#
# Copyright 2026 Battelle Energy Alliance, LLC
# All rights reserved, see NOTICE.txt for full restrictions
# https://github.com/idaholab/prometheus_core/blob/main/NOTICE.txt
#
# Licensed under the MIT License, please see LICENSE for details
# https://github.com/idaholab/prometheus_core/blob/main/LICENSE
#
# SPDX-License-Identifier: MIT

"""Tests for storage client request handling: status mapping and retries (no network)."""

from __future__ import annotations


import httpx
import pytest

from prometheus_api.storage_client import AsyncStorageClient, ConnectionConfig, StorageClient
from prometheus_api.storage_client.auth import AsyncAuthHandler, AuthHandler
from prometheus_api.storage_client.exceptions import (
    APIError,
    AuthenticationError,
    ItemNotFoundError,
    StorageClientError,
    ValidationError,
)

STATUS_CASES = [
    (401, AuthenticationError),
    (404, ItemNotFoundError),
    (400, ValidationError),
    (422, ValidationError),
    (500, APIError),
    (503, APIError),
]


def make_config(max_retries: int = 2) -> ConnectionConfig:
    # A JWT config never contacts the token endpoint, so only the request under test is sent.
    return ConnectionConfig(
        organization_id=1,
        project_id=2,
        jwt_token="test-token",
        base_url="http://nexus.test/api/v1",
        max_retries=max_retries,
    )


def sync_client(handler, max_retries: int = 2) -> StorageClient:
    config = make_config(max_retries)
    client = StorageClient(config)
    client._http_client = httpx.Client(
        base_url=config.base_url, transport=httpx.MockTransport(handler)
    )
    client._auth_handler = AuthHandler(config, client._http_client)
    return client


def async_client(handler, max_retries: int = 2) -> AsyncStorageClient:
    config = make_config(max_retries)
    client = AsyncStorageClient(config)
    client._http_client = httpx.AsyncClient(
        base_url=config.base_url, transport=httpx.MockTransport(handler)
    )
    client._auth_handler = AsyncAuthHandler(config, client._http_client)
    return client


@pytest.mark.parametrize(("status", "expected"), STATUS_CASES)
def test_sync_request_maps_status_to_specific_exception(status, expected):
    """Covers REQ-001-10: the mapped exception type must reach the caller unchanged."""
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(status, json={"error": f"boom {status}"})

    client = sync_client(handler)
    with pytest.raises(expected) as excinfo:
        client._request("GET", "/organizations/1/projects/2/records/9")

    assert type(excinfo.value) is expected
    assert str(excinfo.value) == f"boom {status}"
    assert len(calls) == 1, "HTTP error responses must not be retried"


@pytest.mark.parametrize(("status", "expected"), STATUS_CASES)
async def test_async_request_maps_status_to_specific_exception(status, expected):
    """Covers REQ-001-10: the async client maps statuses exactly like the sync client."""
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(status, json={"error": f"boom {status}"})

    client = async_client(handler)
    with pytest.raises(expected) as excinfo:
        await client._request("GET", "/organizations/1/projects/2/records/9")

    assert type(excinfo.value) is expected
    assert str(excinfo.value) == f"boom {status}"
    assert len(calls) == 1, "HTTP error responses must not be retried"


def test_sync_request_keeps_response_details_on_mapped_errors():
    """Covers REQ-001-10: the response body stays available on ValidationError and APIError."""
    body = {"error": "name is required", "field": "name"}
    client = sync_client(lambda request: httpx.Response(400, json=body))
    with pytest.raises(ValidationError) as validation:
        client._request("POST", "/records")
    assert validation.value.details == body

    client = sync_client(lambda request: httpx.Response(502, json={"message": "bad gateway"}))
    with pytest.raises(APIError) as api:
        client._request("GET", "/records")
    assert api.value.status_code == 502
    assert str(api.value) == "bad gateway"


def test_sync_request_falls_back_to_status_text_for_non_json_errors():
    """Covers REQ-001-10: a non-JSON error body still maps by status."""
    client = sync_client(lambda request: httpx.Response(500, text="<html>oops</html>"))
    with pytest.raises(APIError) as excinfo:
        client._request("GET", "/records")
    assert "oops" in str(excinfo.value)


def test_sync_request_retries_connection_errors_then_raises_storage_client_error():
    """Covers REQ-001-10: connection failures retry max_retries times, then fail generically."""
    calls = []

    def handler(request):
        calls.append(request)
        raise httpx.ConnectError("refused", request=request)

    client = sync_client(handler, max_retries=2)
    with pytest.raises(StorageClientError, match="after 2 retries") as excinfo:
        client._request("GET", "/records")

    assert type(excinfo.value) is StorageClientError
    assert len(calls) == 3


async def test_async_request_retries_timeouts_then_succeeds():
    """Covers REQ-001-10: a transient timeout is retried and the later success is returned."""
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            raise httpx.ReadTimeout("slow", request=request)
        return httpx.Response(200, json={"id": 1})

    client = async_client(handler, max_retries=2)
    response = await client._request("GET", "/records/1")

    assert response.json() == {"id": 1}
    assert len(calls) == 2


def test_sync_request_sends_bearer_token_and_merges_caller_headers():
    """Covers REQ-001-09: auth header present and caller headers merged, not replaced."""
    seen = {}

    def handler(request):
        seen.update(request.headers)
        return httpx.Response(200, json={})

    client = sync_client(handler)
    client._request("GET", "/records", headers={"X-Trace": "abc"})

    assert seen["authorization"] == "Bearer test-token"
    assert seen["x-trace"] == "abc"


def test_sync_request_requires_context_manager():
    """Covers REQ-001-07: requests before initialization raise StorageClientError."""
    client = StorageClient(make_config())
    with pytest.raises(StorageClientError, match="not initialized"):
        client._request("GET", "/records")


def managed_config() -> ConnectionConfig:
    return ConnectionConfig(
        organization_id=1,
        project_id=2,
        api_key="key",
        api_secret="secret",
        base_url="http://nexus.test/api/v1",
        max_retries=2,
    )


def managed_handler(seen):
    """Serve tokens "old-token" then "new-token"; reject the first token on any other path."""
    tokens = iter(["old-token", "new-token"])

    def handler(request):
        if request.url.path.endswith("/oauth/tokens"):
            return httpx.Response(200, text=next(tokens))
        seen.append((request.headers["authorization"], request.headers.get("x-trace")))
        if request.headers["authorization"] == "Bearer old-token":
            return httpx.Response(401, json={"error": "expired"})
        return httpx.Response(200, json={"id": 1})

    return handler


def test_sync_request_retries_a_401_with_the_refreshed_token():
    """Covers REQ-001-11: after one managed-token 401 the retry carries the new token."""
    seen = []
    config = managed_config()
    client = StorageClient(config)
    client._http_client = httpx.Client(
        base_url=config.base_url, transport=httpx.MockTransport(managed_handler(seen))
    )
    client._auth_handler = AuthHandler(config, client._http_client)

    response = client._request("GET", "/records/1", headers={"X-Trace": "abc"})

    assert response.json() == {"id": 1}
    assert seen == [("Bearer old-token", "abc"), ("Bearer new-token", "abc")]


async def test_async_request_retries_a_401_with_the_refreshed_token():
    """Covers REQ-001-11: the async client also retries with the refreshed token."""
    seen = []
    config = managed_config()
    client = AsyncStorageClient(config)
    client._http_client = httpx.AsyncClient(
        base_url=config.base_url, transport=httpx.MockTransport(managed_handler(seen))
    )
    client._auth_handler = AsyncAuthHandler(config, client._http_client)

    response = await client._request("GET", "/records/1", headers={"X-Trace": "abc"})

    assert response.json() == {"id": 1}
    assert seen == [("Bearer old-token", "abc"), ("Bearer new-token", "abc")]


def zero_retry_config() -> ConnectionConfig:
    return managed_config().model_copy(update={"max_retries": 0})


def test_sync_401_refresh_retries_even_when_max_retries_is_zero():
    """Covers REQ-001-11: the retry after a token refresh does not depend on max_retries."""
    seen = []
    config = zero_retry_config()
    client = StorageClient(config)
    client._http_client = httpx.Client(
        base_url=config.base_url, transport=httpx.MockTransport(managed_handler(seen))
    )
    client._auth_handler = AuthHandler(config, client._http_client)

    response = client._request("GET", "/records/1", headers={"X-Trace": "abc"})

    assert response.json() == {"id": 1}
    assert seen == [("Bearer old-token", "abc"), ("Bearer new-token", "abc")]


async def test_async_401_refresh_retries_even_when_max_retries_is_zero():
    """Covers REQ-001-11: the async client also retries after a refresh with max_retries=0."""
    seen = []
    config = zero_retry_config()
    client = AsyncStorageClient(config)
    client._http_client = httpx.AsyncClient(
        base_url=config.base_url, transport=httpx.MockTransport(managed_handler(seen))
    )
    client._auth_handler = AsyncAuthHandler(config, client._http_client)

    response = await client._request("GET", "/records/1", headers={"X-Trace": "abc"})

    assert response.json() == {"id": 1}
    assert seen == [("Bearer old-token", "abc"), ("Bearer new-token", "abc")]


def rejecting_handler(seen):
    """Hand out a fresh token on each exchange, and answer 401 to every request."""
    count = iter(range(1, 100))

    def handler(request):
        if request.url.path.endswith("/oauth/tokens"):
            return httpx.Response(200, text=f"token-{next(count)}")
        seen.append(request.headers["authorization"])
        return httpx.Response(401, json={"error": "nope"})

    return handler


@pytest.mark.parametrize("max_retries", [0, 2])
async def test_401_after_one_refresh_raises_authentication_error(max_retries):
    """Covers REQ-001-11: a 401 that survives the refresh is an AuthenticationError, not a retry loop."""
    config = managed_config().model_copy(update={"max_retries": max_retries})
    sync_seen, async_seen = [], []
    sync = StorageClient(config)
    sync._http_client = httpx.Client(
        base_url=config.base_url, transport=httpx.MockTransport(rejecting_handler(sync_seen))
    )
    sync._auth_handler = AuthHandler(config, sync._http_client)
    asynchronous = AsyncStorageClient(config)
    asynchronous._http_client = httpx.AsyncClient(
        base_url=config.base_url, transport=httpx.MockTransport(rejecting_handler(async_seen))
    )
    asynchronous._auth_handler = AsyncAuthHandler(config, asynchronous._http_client)

    with pytest.raises(AuthenticationError):
        sync._request("GET", "/records/1")
    with pytest.raises(AuthenticationError):
        await asynchronous._request("GET", "/records/1")

    assert sync_seen == async_seen == ["Bearer token-1", "Bearer token-2"]


async def test_connection_errors_are_not_retried_when_max_retries_is_zero():
    """Covers REQ-001-10: max_retries=0 still means one attempt for a connection failure."""
    calls = []

    def handler(request):
        if request.url.path.endswith("/oauth/tokens"):
            return httpx.Response(200, text="token-1")
        calls.append(request)
        raise httpx.ConnectError("refused", request=request)

    config = zero_retry_config()
    sync = StorageClient(config)
    sync._http_client = httpx.Client(
        base_url=config.base_url, transport=httpx.MockTransport(handler)
    )
    sync._auth_handler = AuthHandler(config, sync._http_client)
    asynchronous = AsyncStorageClient(config)
    asynchronous._http_client = httpx.AsyncClient(
        base_url=config.base_url, transport=httpx.MockTransport(handler)
    )
    asynchronous._auth_handler = AsyncAuthHandler(config, asynchronous._http_client)

    with pytest.raises(StorageClientError, match="after 0 retries"):
        sync._request("GET", "/records/1")
    with pytest.raises(StorageClientError, match="after 0 retries"):
        await asynchronous._request("GET", "/records/1")

    assert len(calls) == 2


class Clock:
    """A stand-in for the ``time`` module as the auth module sees it."""

    def __init__(self, now):
        self.now = now

    def time(self):
        return self.now


def counting_token_handler(exchanges):
    def handler(request):
        exchanges.append(request)
        return httpx.Response(200, text=f"token-{len(exchanges)}")

    return handler


async def test_managed_token_is_cached_then_refreshed_five_minutes_before_expiry(monkeypatch):
    """Covers REQ-001-11: a token is cached, and refreshed once it is within 300 s of expiry."""
    clock = Clock(1_000_000.0)
    monkeypatch.setattr("prometheus_api.storage_client.auth.time", clock)
    config = managed_config()
    sync_exchanges, async_exchanges = [], []
    sync_auth = AuthHandler(
        config,
        httpx.Client(
            base_url=config.base_url,
            transport=httpx.MockTransport(counting_token_handler(sync_exchanges)),
        ),
    )
    async_auth = AsyncAuthHandler(
        config,
        httpx.AsyncClient(
            base_url=config.base_url,
            transport=httpx.MockTransport(counting_token_handler(async_exchanges)),
        ),
    )

    first = (sync_auth.get_headers(), await async_auth.get_headers())
    clock.now += 3600 - 301  # one second before the refresh window opens
    cached = (sync_auth.get_headers(), await async_auth.get_headers())
    clock.now += 1  # exactly 300 s before expiry
    refreshed = (sync_auth.get_headers(), await async_auth.get_headers())

    assert [h["Authorization"] for h in first] == ["Bearer token-1"] * 2
    assert cached == first
    assert [h["Authorization"] for h in refreshed] == ["Bearer token-2"] * 2
    assert len(sync_exchanges) == len(async_exchanges) == 2


def test_a_supplied_jwt_is_never_refreshed(monkeypatch):
    """Covers REQ-001-11: a caller-supplied jwt_token is not managed, so it is not exchanged."""
    clock = Clock(1_000_000.0)
    monkeypatch.setattr("prometheus_api.storage_client.auth.time", clock)
    exchanges = []
    config = ConnectionConfig(
        organization_id=1, project_id=2, jwt_token="supplied", base_url="http://nexus.test/api/v1"
    )
    auth = AuthHandler(
        config,
        httpx.Client(
            base_url=config.base_url,
            transport=httpx.MockTransport(counting_token_handler(exchanges)),
        ),
    )

    first = auth.get_headers()
    clock.now += 10 * 3600
    later = auth.get_headers()

    assert first == later == {"Authorization": "Bearer supplied"}
    assert exchanges == []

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

"""The token request built from the generated Nexus operation."""

from __future__ import annotations

from prometheus_api.storage_client import ConnectionConfig
from prometheus_api.storage_client.auth import token_request


def test_token_request_posts_the_key_and_secret_with_no_expiry():
    """Covers REQ-001-11: the same body as before, with the expiry sent as null."""
    config = ConnectionConfig(
        base_url="https://deeplynx.test/api/v1",
        api_key="key",
        api_secret="secret",
        organization_id=1,
        project_id=2,
    )

    method, path, request = token_request(config)

    assert (method, path) == ("POST", "/oauth/tokens")
    assert request == {
        "json": {"apiKey": "key", "apiSecret": "secret", "expirationMinutes": None},
        "headers": {"Content-Type": "application/json"},
    }

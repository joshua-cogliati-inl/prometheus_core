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

"""Authentication handlers for the storage client."""

import time
from typing import Any, Dict, Optional, Tuple
import httpx
from deeplynx_nexus_client.api.token import api_create_token
from deeplynx_nexus_client.models import CreateTokenDto
from .connection import ConnectionConfig
from .exceptions import AuthenticationError
from .nexus_routing import generated_request


def token_request(config: ConnectionConfig) -> Tuple[str, str, Dict[str, Any]]:
    """The token request as ``(method, path, request kwargs)``, from the generated operation.

    The body is the API key and secret with no expiry, so the server's default applies. It is
    sent on the plain httpx client, not through the storage client's ``_request``, because no
    token exists yet to authenticate with.
    """
    body = CreateTokenDto(
        # Both are set whenever the handler gets here (``_refresh_token`` checks ``uses_api_key``).
        api_key=config.api_key,  # type: ignore[arg-type]
        api_secret=config.api_secret,  # type: ignore[arg-type]
        expiration_minutes=None,
    )
    return generated_request(api_create_token, body=body)


class AuthHandler:
    """Synchronous authentication handler with automatic token refresh."""

    def __init__(self, config: ConnectionConfig, client: httpx.Client):
        self.config = config
        self.client = client
        self._jwt_token: Optional[str] = config.jwt_token
        self._token_expiry: Optional[float] = None

        # If JWT token is provided, we don't manage expiry
        if config.jwt_token:
            self._managed_token = False
        else:
            self._managed_token = True

    def get_headers(self) -> Dict[str, str]:
        """Get authentication headers for API requests.

        Returns Authorization header with Bearer token.
        For API key auth, gets a JWT token first.
        """
        # For API key auth, get JWT token first
        if self.config.uses_api_key:
            if not self._jwt_token or (self._managed_token and self._needs_refresh()):
                self._refresh_token()

        return {"Authorization": f"Bearer {self._jwt_token}"}

    def _needs_refresh(self) -> bool:
        """Check if the JWT token needs to be refreshed."""
        if not self._token_expiry:
            return False

        # Refresh if token expires in less than 5 minutes
        return time.time() >= (self._token_expiry - 300)

    def _refresh_token(self) -> None:
        """Refresh the JWT token using API credentials."""
        if not self.config.uses_api_key:
            raise AuthenticationError("Cannot refresh token without API credentials")

        try:
            _, path, request = token_request(self.config)
            response = self.client.post(
                f"{self.config.base_url}{path}", timeout=self.config.timeout, **request
            )
            response.raise_for_status()

            # DeepLynx returns the JWT token directly as plain text
            self._jwt_token = response.text.strip()

            if not self._jwt_token:
                raise AuthenticationError("No token in response")

            # Default expiration is 1 hour (60 minutes)
            expires_in = 3600  # 1 hour in seconds
            self._token_expiry = time.time() + expires_in

        except httpx.HTTPStatusError as e:
            if e.response.status_code == 401:
                raise AuthenticationError("Invalid API credentials")
            elif e.response.status_code == 404:
                raise AuthenticationError("OAuth endpoint not found - check base URL")
            raise AuthenticationError(f"Token refresh failed: {e}")
        except Exception as e:
            raise AuthenticationError(f"Token refresh failed: {e}")


class AsyncAuthHandler:
    """Asynchronous authentication handler with automatic token refresh."""

    def __init__(self, config: ConnectionConfig, client: httpx.AsyncClient):
        self.config = config
        self.client = client
        self._jwt_token: Optional[str] = config.jwt_token
        self._token_expiry: Optional[float] = None

        # If JWT token is provided, we don't manage expiry
        if config.jwt_token:
            self._managed_token = False
        else:
            self._managed_token = True

    async def get_headers(self) -> Dict[str, str]:
        """Get authentication headers for API requests.

        Returns Authorization header with Bearer token.
        For API key auth, gets a JWT token first.
        """
        # For API key auth, get JWT token first
        if self.config.uses_api_key:
            if not self._jwt_token or (self._managed_token and self._needs_refresh()):
                await self._refresh_token()

        return {"Authorization": f"Bearer {self._jwt_token}"}

    def _needs_refresh(self) -> bool:
        """Check if the JWT token needs to be refreshed."""
        if not self._token_expiry:
            return False

        # Refresh if token expires in less than 5 minutes
        return time.time() >= (self._token_expiry - 300)

    async def _refresh_token(self) -> None:
        """Refresh the JWT token using API credentials."""
        if not self.config.uses_api_key:
            raise AuthenticationError("Cannot refresh token without API credentials")

        try:
            _, path, request = token_request(self.config)
            response = await self.client.post(
                f"{self.config.base_url}{path}", timeout=self.config.timeout, **request
            )
            response.raise_for_status()

            # DeepLynx returns the JWT token directly as plain text
            self._jwt_token = response.text.strip()

            if not self._jwt_token:
                raise AuthenticationError("No token in response")

            # Default expiration is 1 hour (60 minutes)
            expires_in = 3600  # 1 hour in seconds
            self._token_expiry = time.time() + expires_in

        except httpx.HTTPStatusError as e:
            if e.response.status_code == 401:
                raise AuthenticationError("Invalid API credentials")
            elif e.response.status_code == 404:
                raise AuthenticationError("OAuth endpoint not found - check base URL")
            raise AuthenticationError(f"Token refresh failed: {e}")
        except Exception as e:
            raise AuthenticationError(f"Token refresh failed: {e}")

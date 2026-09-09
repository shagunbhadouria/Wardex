"""Tests for google_oauth (Rule R-44, R-45, R-102).

Mocks AsyncOAuth2Client's fetch_token/get methods — the actual httpx/
Authlib boundary this module wraps — rather than mocking this module's
own function (that's what app.auth.test_routes.py does at the route
level; these tests verify the exception-conversion logic *inside*
exchange_code_for_userinfo itself, which route-level mocking can never
exercise since it replaces the function under test entirely).
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.auth.google_oauth import exchange_code_for_userinfo
from app.shared.errors import UnauthorizedError


@pytest.mark.asyncio
async def test_exchange_code_returns_userinfo_on_success() -> None:
    with patch(
        "app.auth.google_oauth.AsyncOAuth2Client"
    ) as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.fetch_token = AsyncMock(return_value={"access_token": "x"})
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "sub": "google-sub-123",
            "email": "user@example.com",
            "name": "Test User",
        }
        mock_client.get = AsyncMock(return_value=mock_response)
        mock_client.aclose = AsyncMock()

        result = await exchange_code_for_userinfo("valid-code")

    assert result["sub"] == "google-sub-123"
    assert result["email"] == "user@example.com"
    assert result["name"] == "Test User"


@pytest.mark.asyncio
async def test_exchange_code_raises_on_fetch_token_failure() -> None:
    """Simulates Google rejecting the code itself (invalid/expired/reused)."""
    with patch(
        "app.auth.google_oauth.AsyncOAuth2Client"
    ) as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.fetch_token = AsyncMock(side_effect=Exception("invalid_grant"))
        mock_client.aclose = AsyncMock()

        with pytest.raises(UnauthorizedError) as exc_info:
            await exchange_code_for_userinfo("bad-code")

    assert exc_info.value.code == "INVALID_OAUTH_CODE"


@pytest.mark.asyncio
async def test_exchange_code_raises_on_non_200_userinfo_response() -> None:
    with patch(
        "app.auth.google_oauth.AsyncOAuth2Client"
    ) as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.fetch_token = AsyncMock(return_value={"access_token": "x"})
        mock_response = MagicMock()
        mock_response.status_code = 401
        mock_client.get = AsyncMock(return_value=mock_response)
        mock_client.aclose = AsyncMock()

        with pytest.raises(UnauthorizedError) as exc_info:
            await exchange_code_for_userinfo("code-with-expired-access-token")

    assert exc_info.value.code == "INVALID_OAUTH_CODE"


@pytest.mark.asyncio
async def test_exchange_code_raises_when_userinfo_missing_required_fields() -> None:
    """Google's userinfo response without `sub` or `email` must be
    rejected rather than silently creating a user with missing identity
    fields."""
    with patch(
        "app.auth.google_oauth.AsyncOAuth2Client"
    ) as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.fetch_token = AsyncMock(return_value={"access_token": "x"})
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"name": "No Email Or Sub"}
        mock_client.get = AsyncMock(return_value=mock_response)
        mock_client.aclose = AsyncMock()

        with pytest.raises(UnauthorizedError) as exc_info:
            await exchange_code_for_userinfo("code-missing-fields")

    assert exc_info.value.code == "INVALID_OAUTH_CODE"


@pytest.mark.asyncio
async def test_exchange_code_closes_client_even_on_failure() -> None:
    """aclose() must run via the finally block even when fetch_token
    raises — a leaked httpx client is a real resource leak, not a
    cosmetic issue."""
    with patch(
        "app.auth.google_oauth.AsyncOAuth2Client"
    ) as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.fetch_token = AsyncMock(side_effect=Exception("boom"))
        mock_client.aclose = AsyncMock()

        with pytest.raises(UnauthorizedError):
            await exchange_code_for_userinfo("any-code")

        mock_client.aclose.assert_awaited_once()

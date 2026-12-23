"""Config flow tests (require pytest-homeassistant)."""

from __future__ import annotations

import logging
from typing import Any
from unittest.mock import patch

import aiohttp
import pytest

pytest.importorskip("pytest_homeassistant")

from homeassistant.config_entries import SOURCE_USER  # noqa: E402
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.data_entry_flow import FlowResultType  # noqa: E402
from pytest_homeassistant.common import MockConfigEntry  # noqa: E402
from pytest_homeassistant.test_util.aiohttp import (  # noqa: E402
    AiohttpClientMocker,
)

from custom_components.everscent.const import (  # noqa: E402
    API_BASE,
    CONF_REFRESH_TOKEN,
    DOMAIN,
    FIREBASE_SIGNIN_URL,
    FIREBASE_TOKEN_URL,
)

SETUP = "custom_components.everscent.async_setup_entry"

# Made-up credentials, distinctive enough that finding one in the log can only
# mean the integration put it there.
PASSWORD = "made-up-password-41c7"
REFRESH_TOKEN = "made-up-refresh-token-9d2e"
ROTATED_TOKEN = "made-up-rotated-token-5b8a"
ID_TOKEN = "made-up-id-token-7f36"
SECRETS = (PASSWORD, REFRESH_TOKEN, ROTATED_TOKEN, ID_TOKEN)


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Allow Home Assistant to load the custom integration during tests."""
    return


async def _start_user_flow(hass: HomeAssistant, step: str) -> dict:
    """Open the flow and select a menu option, returning the next step."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.MENU
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": step}
    )


async def test_credentials_flow(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Email/password login creates an entry with the refresh token."""
    aioclient_mock.post(
        FIREBASE_SIGNIN_URL,
        json={"idToken": "id", "refreshToken": "refresh-xyz", "expiresIn": "3600"},
    )
    result = await _start_user_flow(hass, "credentials")
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "credentials"

    with patch(SETUP, return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_EMAIL: "user@example.com", CONF_PASSWORD: "pw"},
        )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "user@example.com"
    # The whole of what's stored: never the password.
    assert result["data"] == {
        CONF_EMAIL: "user@example.com",
        CONF_REFRESH_TOKEN: "refresh-xyz",
    }


async def test_credentials_invalid_auth(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Bad credentials show an error on the form."""
    aioclient_mock.post(
        FIREBASE_SIGNIN_URL,
        status=400,
        json={"error": {"message": "INVALID_LOGIN_CREDENTIALS"}},
    )
    result = await _start_user_flow(hass, "credentials")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_EMAIL: "user@example.com", CONF_PASSWORD: "wrong"},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_token_flow(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Pasting a refresh token validates it and creates an entry."""
    aioclient_mock.post(
        FIREBASE_TOKEN_URL,
        json={
            "id_token": "id",
            "refresh_token": "refresh-xyz",
            "expires_in": "3600",
        },
    )
    aioclient_mock.get(
        f"{API_BASE}/User/user-context",
        json={"name": "Raine", "email": "user@example.com", "phone": "1"},
    )
    result = await _start_user_flow(hass, "token")
    assert result["step_id"] == "token"

    with patch(SETUP, return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_REFRESH_TOKEN: "refresh-xyz"}
        )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "user@example.com"
    assert result["result"].unique_id == "user@example.com"
    assert result["data"] == {
        CONF_EMAIL: "user@example.com",
        CONF_REFRESH_TOKEN: "refresh-xyz",
    }


async def test_token_flow_invalid(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A rejected refresh token shows an error."""
    aioclient_mock.post(
        FIREBASE_TOKEN_URL,
        status=400,
        json={"error": {"message": "TOKEN_EXPIRED"}},
    )
    result = await _start_user_flow(hass, "token")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_REFRESH_TOKEN: "revoked"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_credentials_cannot_connect(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A network failure during login shows cannot_connect."""
    aioclient_mock.post(FIREBASE_SIGNIN_URL, exc=aiohttp.ClientConnectionError())
    result = await _start_user_flow(hass, "credentials")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_EMAIL: "user@example.com", CONF_PASSWORD: "pw"},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_token_flow_cannot_connect(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A Firebase outage during token validation shows cannot_connect."""
    aioclient_mock.post(
        FIREBASE_TOKEN_URL,
        status=503,
        json={"error": {"message": "UNAVAILABLE"}},
    )
    result = await _start_user_flow(hass, "token")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_REFRESH_TOKEN: "refresh-xyz"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_reauth_with_a_password_stores_only_the_new_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Signing in again replaces the token, and doesn't store the password."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="user@example.com",
        data={CONF_EMAIL: "user@example.com", CONF_REFRESH_TOKEN: "revoked"},
    )
    entry.add_to_hass(hass)
    aioclient_mock.post(
        FIREBASE_SIGNIN_URL,
        json={"idToken": ID_TOKEN, "refreshToken": REFRESH_TOKEN},
    )
    result = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "credentials"}
    )
    with patch(SETUP, return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_EMAIL: "user@example.com", CONF_PASSWORD: PASSWORD},
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data == {
        CONF_EMAIL: "user@example.com",
        CONF_REFRESH_TOKEN: REFRESH_TOKEN,
    }


# Each failure's log line is checked as well, so these can't pass only because
# nothing was logged.
@pytest.mark.parametrize(
    ("response", "error", "logged"),
    [
        pytest.param(
            {"json": {"idToken": ID_TOKEN, "refreshToken": REFRESH_TOKEN}},
            None,
            "",
            id="success",
        ),
        pytest.param(
            {
                "status": 400,
                "json": {"error": {"message": "INVALID_LOGIN_CREDENTIALS"}},
            },
            "invalid_auth",
            "EverScent login failed",
            id="wrong password",
        ),
        pytest.param(
            {"exc": aiohttp.ClientConnectionError()},
            "cannot_connect",
            "Could not reach EverScent",
            id="unreachable",
        ),
        pytest.param(
            {"json": {"refreshToken": REFRESH_TOKEN}},
            "unknown",
            "Unexpected error during EverScent login",
            id="unexpected answer",
        ),
    ],
)
async def test_credentials_flow_logs_no_secret(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    caplog: pytest.LogCaptureFixture,
    response: dict[str, Any],
    error: str | None,
    logged: str,
) -> None:
    """Neither the password nor a token is logged, however signing in ends."""
    caplog.set_level(logging.DEBUG)
    aioclient_mock.post(FIREBASE_SIGNIN_URL, **response)
    result = await _start_user_flow(hass, "credentials")
    with patch(SETUP, return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_EMAIL: "user@example.com", CONF_PASSWORD: PASSWORD},
        )
        await hass.async_block_till_done()

    assert (result.get("errors") or {}).get("base") == error
    assert logged in caplog.text
    assert [secret for secret in SECRETS if secret in caplog.text] == []


@pytest.mark.parametrize(
    ("response", "error", "logged"),
    [
        pytest.param(
            {"json": {"id_token": ID_TOKEN, "refresh_token": ROTATED_TOKEN}},
            None,
            "",
            id="success",
        ),
        pytest.param(
            {"status": 400, "json": {"error": {"message": "TOKEN_EXPIRED"}}},
            "invalid_auth",
            "EverScent token validation failed",
            id="revoked token",
        ),
        pytest.param(
            {"exc": aiohttp.ClientConnectionError()},
            "cannot_connect",
            "Could not reach EverScent",
            id="unreachable",
        ),
        pytest.param(
            {"json": {"refresh_token": ROTATED_TOKEN}},
            "unknown",
            "Unexpected error validating EverScent token",
            id="unexpected answer",
        ),
    ],
)
async def test_token_flow_logs_no_secret(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    caplog: pytest.LogCaptureFixture,
    response: dict[str, Any],
    error: str | None,
    logged: str,
) -> None:
    """No token is logged, whether the pasted one is accepted or not."""
    caplog.set_level(logging.DEBUG)
    aioclient_mock.post(FIREBASE_TOKEN_URL, **response)
    aioclient_mock.get(
        f"{API_BASE}/User/user-context", json={"email": "user@example.com"}
    )
    result = await _start_user_flow(hass, "token")
    with patch(SETUP, return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_REFRESH_TOKEN: REFRESH_TOKEN}
        )
        await hass.async_block_till_done()

    assert (result.get("errors") or {}).get("base") == error
    assert logged in caplog.text
    assert [secret for secret in SECRETS if secret in caplog.text] == []

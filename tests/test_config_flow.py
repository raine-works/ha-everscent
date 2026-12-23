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
    # The entry holds the email and the refresh token, never the password.
    assert result["data"] == {
        CONF_EMAIL: "user@example.com",
        CONF_REFRESH_TOKEN: "refresh-xyz",
    }
    assert CONF_PASSWORD not in result["result"].data


async def test_reauth_credentials_flow(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry: Any
) -> None:
    """Reauth with a password stores the new refresh token, not the password."""
    config_entry.add_to_hass(hass)
    aioclient_mock.post(
        FIREBASE_SIGNIN_URL,
        json={"idToken": "id", "refreshToken": "refresh-new", "expiresIn": "3600"},
    )
    result = await config_entry.start_reauth_flow(hass)
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "credentials"}
    )

    with patch(SETUP, return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_EMAIL: "user@example.com", CONF_PASSWORD: "pw"},
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert dict(config_entry.data) == {
        CONF_EMAIL: "user@example.com",
        CONF_REFRESH_TOKEN: "refresh-new",
    }


# Distinctive values, so finding one in the log can only mean it leaked.
SECRET_PASSWORD = "hunter2-secret-password"
SECRET_TOKEN = "secret-refresh-token-abc123"


@pytest.mark.parametrize(
    ("step", "user_input", "mock"),
    [
        (
            "credentials",
            {CONF_EMAIL: "user@example.com", CONF_PASSWORD: SECRET_PASSWORD},
            {
                "url": FIREBASE_SIGNIN_URL,
                "json": {
                    "idToken": "id",
                    "refreshToken": SECRET_TOKEN,
                    "expiresIn": "3600",
                },
            },
        ),
        (
            "credentials",
            {CONF_EMAIL: "user@example.com", CONF_PASSWORD: SECRET_PASSWORD},
            {
                "url": FIREBASE_SIGNIN_URL,
                "status": 400,
                "json": {"error": {"message": "INVALID_LOGIN_CREDENTIALS"}},
            },
        ),
        (
            "credentials",
            {CONF_EMAIL: "user@example.com", CONF_PASSWORD: SECRET_PASSWORD},
            {"url": FIREBASE_SIGNIN_URL, "exc": aiohttp.ClientConnectionError()},
        ),
        (
            "token",
            {CONF_REFRESH_TOKEN: SECRET_TOKEN},
            {
                "url": FIREBASE_TOKEN_URL,
                "json": {
                    "id_token": "id",
                    "refresh_token": SECRET_TOKEN,
                    "expires_in": "3600",
                },
            },
        ),
        (
            "token",
            {CONF_REFRESH_TOKEN: SECRET_TOKEN},
            {
                "url": FIREBASE_TOKEN_URL,
                "status": 400,
                "json": {"error": {"message": "TOKEN_EXPIRED"}},
            },
        ),
    ],
    ids=[
        "credentials-ok",
        "credentials-invalid",
        "credentials-unreachable",
        "token-ok",
        "token-invalid",
    ],
)
async def test_flow_never_logs_secrets(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    caplog: pytest.LogCaptureFixture,
    step: str,
    user_input: dict[str, str],
    mock: dict[str, Any],
) -> None:
    """Neither the password nor the refresh token reaches the log, even at DEBUG."""
    caplog.set_level(logging.DEBUG)
    aioclient_mock.post(**mock)
    aioclient_mock.get(
        f"{API_BASE}/User/user-context",
        json={"name": "Raine", "email": "user@example.com", "phone": "1"},
    )
    result = await _start_user_flow(hass, step)

    with patch(SETUP, return_value=True):
        await hass.config_entries.flow.async_configure(result["flow_id"], user_input)
        await hass.async_block_till_done()

    assert SECRET_PASSWORD not in caplog.text
    assert SECRET_TOKEN not in caplog.text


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

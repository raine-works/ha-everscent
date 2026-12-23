"""Services for EverScent (schedule management)."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
import homeassistant.helpers.config_validation as cv
import voluptuous as vol

from .const import DOMAIN
from .coordinator import EverScentDataUpdateCoordinator, translate_api_errors

# The integration's action names (``everscent.<name>``), described in
# services.yaml.
SERVICE_SET_SCHEDULE = "set_schedule"
SERVICE_DELETE_SCHEDULE = "delete_schedule"

# The actions' field names, as declared in services.yaml. Days run 0 (Sunday)
# to 6 (Saturday); diffusing and pausing are in seconds; concentration is 1-3.
ATTR_DEVICE_ID = "device_id"
ATTR_SCHEDULE_GROUP_ID = "schedule_group_id"
ATTR_DAYS = "days"
ATTR_START_TIME = "start_time"
ATTR_END_TIME = "end_time"
ATTR_STANDARD_SETTING_ID = "standard_setting_id"
ATTR_DIFFUSING = "diffusing_seconds"
ATTR_PAUSING = "pausing_seconds"
ATTR_CONCENTRATION = "concentration"

# Validates ``set_schedule``: the device, days and start and end times (HH:MM,
# passed to the API as given) are required, and a schedule group ID updates that
# schedule instead of creating one. The intensity is either a standard setting ID
# or custom diffusing/pausing/concentration values; the handler rejects a call
# that gives neither.
SET_SCHEDULE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_DEVICE_ID): vol.Coerce(int),
        vol.Optional(ATTR_SCHEDULE_GROUP_ID): cv.string,
        vol.Required(ATTR_DAYS): vol.All(
            cv.ensure_list, [vol.All(vol.Coerce(int), vol.Range(min=0, max=6))]
        ),
        vol.Required(ATTR_START_TIME): cv.string,
        vol.Required(ATTR_END_TIME): cv.string,
        vol.Optional(ATTR_STANDARD_SETTING_ID): vol.Coerce(int),
        vol.Optional(ATTR_DIFFUSING): vol.Coerce(int),
        vol.Optional(ATTR_PAUSING): vol.Coerce(int),
        vol.Optional(ATTR_CONCENTRATION): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=3)
        ),
    }
)

# Validates ``delete_schedule``: only the schedule group ID to delete.
DELETE_SCHEDULE_SCHEMA = vol.Schema({vol.Required(ATTR_SCHEDULE_GROUP_ID): cv.string})


def _coordinators(hass: HomeAssistant) -> list[EverScentDataUpdateCoordinator]:
    """Return every account's coordinator; without any, the action is refused."""
    coordinators: list[EverScentDataUpdateCoordinator] = [
        entry.runtime_data
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state.recoverable and getattr(entry, "runtime_data", None)
    ]
    if not coordinators:
        raise ServiceValidationError("No EverScent account is configured")
    return coordinators


def _find_device_coordinator(
    hass: HomeAssistant, device_id: int
) -> EverScentDataUpdateCoordinator:
    """Return the coordinator of the account ``device_id`` is on."""
    for coordinator in _coordinators(hass):
        if device_id in coordinator.data:
            return coordinator
    raise ServiceValidationError(f"Unknown EverScent device id {device_id}")


def _find_schedule_coordinator(
    hass: HomeAssistant, schedule_group_id: str
) -> EverScentDataUpdateCoordinator:
    """Return the coordinator of the account ``schedule_group_id`` is on.

    With one account it's that one's, even for a schedule newer than its last poll.
    """
    coordinators = _coordinators(hass)
    if len(coordinators) == 1:
        return coordinators[0]
    for coordinator in coordinators:
        for device in coordinator.data.values():
            if any(
                schedule["scheduleGroupId"] == schedule_group_id
                for schedule in device["schedules"]
            ):
                return coordinator
    raise ServiceValidationError(
        f"Unknown EverScent schedule group id {schedule_group_id}"
    )


async def _handle_set_schedule(call: ServiceCall) -> None:
    """Create or update a schedule."""
    data = call.data
    device_id = data[ATTR_DEVICE_ID]
    coordinator = _find_device_coordinator(call.hass, device_id)

    payload: dict[str, Any] = {
        "deviceId": device_id,
        "days": data[ATTR_DAYS],
        "startTime": data[ATTR_START_TIME],
        "endTime": data[ATTR_END_TIME],
        "isActive": True,
    }

    if ATTR_STANDARD_SETTING_ID in data:
        payload["isStandardSetting"] = True
        payload["standardSettingId"] = data[ATTR_STANDARD_SETTING_ID]
    elif all(k in data for k in (ATTR_DIFFUSING, ATTR_PAUSING, ATTR_CONCENTRATION)):
        payload["isStandardSetting"] = False
        payload["customSetting"] = {
            "diffusing": data[ATTR_DIFFUSING],
            "pausing": data[ATTR_PAUSING],
            "concentration": data[ATTR_CONCENTRATION],
        }
    else:
        raise ServiceValidationError(
            "Provide either standard_setting_id, or all of diffusing_seconds, "
            "pausing_seconds and concentration"
        )

    with translate_api_errors():
        if ATTR_SCHEDULE_GROUP_ID in data:
            payload["scheduleGroupId"] = data[ATTR_SCHEDULE_GROUP_ID]
            await coordinator.client.async_update_schedule(payload)
        else:
            await coordinator.client.async_create_schedule(payload)

    await coordinator.async_request_refresh()


async def _handle_delete_schedule(call: ServiceCall) -> None:
    """Delete a schedule by its group id."""
    schedule_group_id = call.data[ATTR_SCHEDULE_GROUP_ID]
    coordinator = _find_schedule_coordinator(call.hass, schedule_group_id)
    with translate_api_errors():
        await coordinator.client.async_delete_schedule(schedule_group_id)
    await coordinator.async_request_refresh()


def async_setup_services(hass: HomeAssistant) -> None:
    """Register the integration's actions (called once, from ``async_setup``)."""
    hass.services.async_register(
        DOMAIN, SERVICE_SET_SCHEDULE, _handle_set_schedule, SET_SCHEDULE_SCHEMA
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_DELETE_SCHEDULE,
        _handle_delete_schedule,
        DELETE_SCHEDULE_SCHEMA,
    )

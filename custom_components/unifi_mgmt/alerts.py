"""Tell the user something happened: in Home Assistant and, if set, on a phone."""

from __future__ import annotations

import logging

from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant

from .settings import async_get_settings_manager

_LOGGER = logging.getLogger(__name__)


def notify_services(hass: HomeAssistant) -> list[str]:
    """The notify actions a user can pick (``notify.<name>``), sorted."""
    services = hass.services.async_services_for_domain("notify")
    return sorted(
        name
        for name in services
        if name not in ("persistent_notification", "send_message")
    )


async def async_alert(
    hass: HomeAssistant,
    message: str,
    *,
    title: str,
    notification_id: str,
    push: bool = True,
) -> None:
    """Show a Home Assistant notification and send it to the notify target.

    ``push`` False keeps it in Home Assistant only (e.g. "run started").
    A missing or failing notify action never stops the caller.
    """
    persistent_notification.async_create(
        hass, message, title=title, notification_id=notification_id
    )
    if not push:
        return
    settings = await async_get_settings_manager(hass)
    target = settings.notify_target
    if not target:
        return
    if not hass.services.has_service("notify", target):
        _LOGGER.warning(
            "UniFi Mgmt notify target notify.%s doesn't exist; "
            "pick another one on the Configuration tab",
            target,
        )
        return
    try:
        await hass.services.async_call(
            "notify",
            target,
            # Notify messages are plain text: drop the Markdown bold.
            {"title": title, "message": message.replace("**", "")},
            blocking=False,
        )
    except Exception:  # noqa: BLE001
        _LOGGER.warning("Could not send to notify.%s", target, exc_info=True)

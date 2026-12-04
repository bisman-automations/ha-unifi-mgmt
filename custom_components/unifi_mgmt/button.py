"""Buttons: start an ordered restart or update, or cancel the one running."""

from __future__ import annotations

import contextlib

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, KIND_RESTART, KIND_UPDATE
from .entity import UnifiMgmtEntity
from .panel import AlreadyRunning, async_run_exclusive

RESTART_ALL = ButtonEntityDescription(key="restart_all", translation_key="restart_all")
UPDATE_ALL = ButtonEntityDescription(key="update_all", translation_key="update_all")
CANCEL_RUN = ButtonEntityDescription(key="cancel_run", translation_key="cancel_run")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the run buttons."""
    async_add_entities(
        [
            RunButton(entry, RESTART_ALL, KIND_RESTART),
            RunButton(entry, UPDATE_ALL, KIND_UPDATE),
            CancelButton(entry, CANCEL_RUN),
        ]
    )


class RunButton(UnifiMgmtEntity, ButtonEntity):
    """Start an ordered restart or update; it runs on after the press."""

    def __init__(self, entry: ConfigEntry, description, kind: str) -> None:
        super().__init__(entry, description)
        self._entry = entry
        self._kind = kind

    async def async_press(self) -> None:
        if self.hass.data.get(DOMAIN, {}).get("restart_all_running"):
            raise HomeAssistantError(str(AlreadyRunning()))

        async def _run() -> None:
            # Another run started in the meantime: this press does nothing.
            with contextlib.suppress(AlreadyRunning):
                await async_run_exclusive(self.hass, self._kind)

        # A run takes minutes: don't hold the button press open for it.
        self._entry.async_create_background_task(
            self.hass, _run(), f"{DOMAIN} ordered {self._kind}"
        )


class CancelButton(UnifiMgmtEntity, ButtonEntity):
    """Stop the ordered run after the device it's on."""

    async def async_press(self) -> None:
        domain_data = self.hass.data.setdefault(DOMAIN, {})
        if domain_data.get("restart_all_running"):
            domain_data["cancel_restart"] = True

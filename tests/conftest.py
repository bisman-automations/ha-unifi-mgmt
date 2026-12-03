"""Pytest configuration for UniFi Mgmt."""

from __future__ import annotations

import sys
from pathlib import Path

# Repo root on path so `custom_components.unifi_mgmt` imports resolve
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

pytest_plugins = "pytest_homeassistant_custom_component"

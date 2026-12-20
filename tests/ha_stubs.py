"""Minimal Home Assistant stubs so offline tests can import integration modules."""

from __future__ import annotations

import sys
import types


def _module(name: str) -> types.ModuleType:
    module = types.ModuleType(name)
    sys.modules[name] = module
    return module


def install_ha_stubs() -> None:
    existing = sys.modules.get("homeassistant")
    if existing is not None and getattr(existing, "_evn_stub", False):
        return
    if existing is not None:
        return

    homeassistant = _module("homeassistant")
    homeassistant._evn_stub = True
    _module("homeassistant.components")
    sensor = _module("homeassistant.components.sensor")
    number = _module("homeassistant.components.number")
    button = _module("homeassistant.components.button")
    const = _module("homeassistant.const")
    core = _module("homeassistant.core")
    _module("homeassistant.helpers")
    coordinator = _module("homeassistant.helpers.update_coordinator")
    entries = _module("homeassistant.config_entries")

    class SensorDeviceClass:
        DATE = "date"
        MONETARY = "monetary"
        TIMESTAMP = "timestamp"

    class SensorStateClass:
        TOTAL = "total"
        TOTAL_INCREASING = "total_increasing"

    class SensorEntity:
        pass

    sensor.SensorDeviceClass = SensorDeviceClass
    sensor.SensorEntity = SensorEntity
    sensor.SensorStateClass = SensorStateClass

    class NumberEntity:
        pass

    class NumberMode:
        BOX = "box"

    number.NumberEntity = NumberEntity
    number.NumberMode = NumberMode

    class ButtonEntity:
        pass

    button.ButtonEntity = ButtonEntity

    class EntityCategory:
        CONFIG = "config"
        DIAGNOSTIC = "diagnostic"

    const.EntityCategory = EntityCategory

    class HomeAssistant:
        pass

    core.HomeAssistant = HomeAssistant

    class CoordinatorEntity:
        def __class_getitem__(cls, item):
            return cls

        def __init__(self, coordinator):
            self.coordinator = coordinator

    class TimestampDataUpdateCoordinator:
        def __class_getitem__(cls, item):
            return cls

        def __init__(self, *args, **kwargs):
            pass

    class UpdateFailed(Exception):
        pass

    coordinator.CoordinatorEntity = CoordinatorEntity
    coordinator.TimestampDataUpdateCoordinator = TimestampDataUpdateCoordinator
    coordinator.UpdateFailed = UpdateFailed

    class ConfigEntry:
        pass

    entries.ConfigEntry = ConfigEntry

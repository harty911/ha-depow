"""Local client for the Depow charger (Tuya protocol).

This module does NOT import Home Assistant: it is the "device library".
HA asks integrations to keep protocol code out of the integration
(ideally in a PyPI package). Keeping it separate makes the split visible,
and lets you try it with a plain Python script.

Every method here is BLOCKING (network I/O): HA must run them in its
executor, never directly in the event loop.
"""

import json
from typing import Any

import tinytuya

TIMEOUT = 5  # seconds

# Data point holding the measurements, as a JSON string (see findings/DEPOW.md):
# {"L1":[V*10, A*10, kW*10], "L2":..., "L3":..., "t": °C*10, "p": kW*10, "d": s, "e": kWh*10}
DP_METRICS = "102"


def parse_metrics(dps: dict[str, Any]) -> dict[str, float]:
    """Decode DP 102 into real units. Missing values are left out."""
    try:
        raw = json.loads(dps[DP_METRICS])
    except (KeyError, TypeError, ValueError):
        return {}
    scales = {"t": ("temperature", 0.1), "p": ("power", 0.1)}  # °C, kW
    return {name: raw[key] * scale for key, (name, scale) in scales.items() if isinstance(raw.get(key), (int, float))}


class DepowError(Exception):
    """Base error of the library."""


class CannotConnect(DepowError):
    """The charger does not answer."""


class InvalidAuth(DepowError):
    """The charger answers, but the local key or protocol version is wrong."""


class DepowClient:
    """One charger, reached on the local network."""

    def __init__(self, host: str, device_id: str, local_key: str, version: str) -> None:
        self._device = tinytuya.Device(device_id, host, local_key, version=float(version))
        self._device.set_socketTimeout(TIMEOUT)
        self._device.set_socketRetryLimit(1)

    def get_status(self) -> dict[str, Any]:
        """Read all data points (DPs) once. Blocking."""
        result = self._device.status()
        # tinytuya does not raise: it returns errors as {"Err": code, "Error": text}
        if not isinstance(result, dict):
            raise CannotConnect("No response from the charger")
        if "Err" in result:
            message = f"{result.get('Error')} (code {result['Err']})"
            if str(result["Err"]) == str(tinytuya.ERR_KEY_OR_VER):
                raise InvalidAuth(message)
            raise CannotConnect(message)
        return result.get("dps", {})

    def close(self) -> None:
        """Close the socket, if any."""
        self._device.close()

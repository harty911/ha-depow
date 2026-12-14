"""Local client for the Depow charger (Tuya protocol).

This module does NOT import Home Assistant: it is the "device library".
HA asks integrations to keep protocol code out of the integration
(ideally in a PyPI package). Keeping it separate makes the split visible,
and lets you try it with a plain Python script.

Every method here is BLOCKING (network I/O): HA must run them in its
executor, never directly in the event loop.
"""

from typing import Any

import tinytuya

TIMEOUT = 5  # seconds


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

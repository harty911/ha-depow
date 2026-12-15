"""Find Tuya devices on the local network.

Like api.py, this module does not import Home Assistant. But it uses asyncio
instead of a thread: nothing blocks here, so it can run in HA's event loop.

Recent devices (protocol 3.5, like the Depow charger) stay silent until
someone asks "who is there?" on UDP port 7000. Older ones announce themselves
every few seconds on ports 6666 and 6667.
"""

import asyncio
from dataclasses import dataclass
import json
import logging
import socket

import tinytuya
from tinytuya.scanner import send_discovery_request

_LOGGER = logging.getLogger(__name__)

PORTS = (6666, 6667, 7000)
ATTEMPTS, WAIT = 3, 2  # ask 3 times (UDP packets can be lost), wait 2 s each time

DEPOW_PRODUCT_KEYS = {"gxrtu5vljdthtd3g"}  # "dé EV Charger"


@dataclass(frozen=True)
class DiscoveredDevice:
    device_id: str
    host: str
    version: str
    is_depow: bool


class _Listener(asyncio.DatagramProtocol):
    """asyncio calls datagram_received() for each UDP packet."""

    def __init__(self, found: dict[str, DiscoveredDevice]) -> None:
        self._found = found

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        try:
            # The messages are encrypted with a key known by everyone
            message = json.loads(tinytuya.decrypt_udp(data))
            device = DiscoveredDevice(
                device_id=message["gwId"],
                host=message["ip"],
                version=message["version"],
                is_depow=message.get("productKey") in DEPOW_PRODUCT_KEYS,
            )
        except Exception:  # not for us, e.g. our own question coming back
            return
        self._found[device.device_id] = device


async def discover(wanted_host: str | None = None) -> list[DiscoveredDevice]:
    """Ask who is there, and collect the answers for a few seconds.

    Stops early if `wanted_host` answers.
    """
    found: dict[str, DiscoveredDevice] = {}
    transports = []
    try:
        for port in PORTS:
            try:
                transport, _ = await asyncio.get_running_loop().create_datagram_endpoint(
                    lambda: _Listener(found),
                    local_addr=("0.0.0.0", port),
                    # Share the port with other Tuya integrations
                    reuse_port=hasattr(socket, "SO_REUSEPORT") or None,
                )
                transports.append(transport)
            except OSError as err:
                _LOGGER.warning("Cannot listen on UDP port %s: %s", port, err)

        for _ in range(ATTEMPTS):
            await asyncio.to_thread(send_discovery_request)  # this one blocks a little
            await asyncio.sleep(WAIT)
            if any(device.host == wanted_host for device in found.values()):
                break
    finally:
        for transport in transports:
            transport.close()
    _LOGGER.debug("Discovered: %s", found)
    return list(found.values())

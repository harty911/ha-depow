"""Local client for the Depow charger (Tuya protocol).

This module does NOT import Home Assistant: it is the "device library".
HA asks integrations to keep protocol code out of the integration
(ideally in a PyPI package). Keeping it separate makes the split visible,
and lets you try it with a plain Python script.

tinytuya is BLOCKING (network I/O). Two ways to use this client:
- get_status(): one blocking read, HA runs it in its executor;
- start() / stop(): a background thread keeps a connection open and
  calls on_dps() each time the charger pushes new values. Meanwhile,
  send() hands it the values to write.
"""

from collections.abc import Callable
import json
import logging
import queue
import threading
import time
from typing import Any

import tinytuya

_LOGGER = logging.getLogger(__name__)

TIMEOUT = 5  # seconds, to connect and to read a status
# Seconds receive() waits when nothing is pushed (a push wakes it at once).
# Also the max delay for stop() to be noticed: keep it well under HEARTBEAT_INTERVAL.
RECEIVE_TIMEOUT = 2
HEARTBEAT_INTERVAL = 10  # seconds, keeps the connection alive
STATUS_INTERVAL = 300  # seconds, full status now and then, in case a push was missed
MIN_BACKOFF, MAX_BACKOFF = 5, 60  # seconds before reconnecting, doubled on each failure
# tinytuya also reports a failed session key negotiation (protocol 3.4+) as
# "check device key or version", e.g. after a Wi-Fi glitch. So the key is only
# deemed wrong after this many failures in a row (about 8 minutes with the backoff).
AUTH_FAILURES_BEFORE_REAUTH = 10

# Data point holding the measurements, as a JSON string:
# {"L1":[V*10, A*10, kW*10], "L2":..., "L3":..., "t": °C*10, "p": kW*10, "d": s, "e": kWh*10}
DP_METRICS = "102"
# State of the charger, as a number. The source of truth.
DP_WORK_STATE = "101"
# The same state as text, named "debug" by the vendor. It can stay stale for hours
# (seen: PAUSE while charging at 6 A): only kept for the diagnostics.
DP_STATUS_DEBUG = "109"
# OUR names for the states, borrowed from DP 109 but not read from it: renaming one
# would break history, automations, translations and the card. Never rename them.
STATUSES = ["sleep", "idle", "idleins", "working", "wait", "errorpause", "pause", "stop", "empty"]
VEHICLE_CONNECTED_STATUSES = {"idleins", "working", "wait", "errorpause", "pause", "stop"}
# DP 101 code -> status. From the vendor's own table (shared in
# github.com/lachand/EV_charger, discussion #113), checked on our charger for
# 200, 202, 204 and 300. An unknown code is logged once, to complete this table.
WORK_STATES = {
    101: "sleep",
    200: "idleins",  # vehicle plugged in
    201: "stop",  # charge finished
    202: "wait",  # waiting for the scheduled window
    204: "pause",
    300: "working",
    # Protections: the charge is stopped on a fault
    400: "errorpause",  # overcurrent
    401: "errorpause",  # overvoltage
    402: "errorpause",  # undervoltage
    403: "errorpause",  # over-temperature
    500: "errorpause",  # self-test failed
    501: "errorpause",  # leakage current
    502: "errorpause",  # relay fault
    503: "errorpause",  # leakage self-test failed
    504: "errorpause",  # control pilot fault
    507: "errorpause",  # earth fault
}
_unknown_work_states: set[str] = set()

# Commands and settings (writable)
DP_DO_CHARGE = "140"  # bool, start/stop. A command: the charger does not report it
DP_CHARGE_CURRENT = "150"  # int, A
DP_CHARGE_MODE = "151"  # JSON string: {"m": mode, "dt": ?, "ss": "01:00", "se": "07:25"}
MODE_IMMEDIATE, MODE_SCHEDULED = 0, 2  # field "m". 1 was never seen: a countdown?


def parse_metrics(dps: dict[str, Any]) -> dict[str, float]:
    """Decode DP 102 into real units. Missing values are left out."""
    try:
        raw = json.loads(dps[DP_METRICS])
    except (KeyError, TypeError, ValueError):
        return {}
    values = {}
    # Single values: key in the JSON -> (our name, scale)
    for key, (name, scale) in {"t": ("temperature", 0.1), "p": ("power", 0.1), "e": ("energy", 0.1)}.items():
        if isinstance(raw.get(key), (int, float)):
            values[name] = raw[key] * scale  # °C, kW, kWh
    # Phase 1: [voltage, current, power], in 0.1 units
    if isinstance(raw.get("L1"), list) and len(raw["L1"]) == 3:
        values["voltage_l1"] = raw["L1"][0] * 0.1  # V
        values["current_l1"] = raw["L1"][1] * 0.1  # A
    return values


def parse_status(dps: dict[str, Any]) -> str | None:
    """The status ("working"...) from DP 101, or None if missing or unknown."""
    code = dps.get(DP_WORK_STATE)
    if code is None:
        return None
    status = WORK_STATES.get(code) if isinstance(code, int) else None
    if status is None and repr(code) not in _unknown_work_states:
        _unknown_work_states.add(repr(code))  # repr: any value, even a list, fits in a set
        _LOGGER.warning(
            "Unknown work state code %s (DP %s says %s), please report it",
            code,
            DP_STATUS_DEBUG,
            dps.get(DP_STATUS_DEBUG),
        )
    return status


def parse_charge_mode(dps: dict[str, Any]) -> dict[str, Any]:
    """Decode DP 151, or {} if it is missing or malformed."""
    try:
        mode = json.loads(dps[DP_CHARGE_MODE])
    except (KeyError, TypeError, ValueError):
        return {}
    return mode if isinstance(mode, dict) else {}


class DepowError(Exception):
    """Base error of the library."""


class CannotConnect(DepowError):
    """The charger does not answer."""


class InvalidAuth(DepowError):
    """The charger answers, but the local key or protocol version is wrong."""


def _check(result: Any) -> dict[str, Any]:
    """tinytuya does not raise: it returns errors as {"Err": code, "Error": text}."""
    if not isinstance(result, dict):
        raise CannotConnect("No response from the charger")
    if "Err" in result:
        message = f"{result.get('Error')} (code {result['Err']})"
        if str(result["Err"]) == str(tinytuya.ERR_KEY_OR_VER):
            raise InvalidAuth(message)
        raise CannotConnect(message)
    return result


class DepowClient:
    """One charger, reached on the local network."""

    def __init__(
        self,
        host: str,
        device_id: str,
        local_key: str,
        version: str,
        exchange_logger: logging.Logger = _LOGGER,
    ) -> None:
        """`exchange_logger` gets one debug line per message sent or received."""
        self._args = (device_id, host, local_key, float(version))
        self._exchanges = exchange_logger
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._commands: queue.Queue[dict[str, Any]] = queue.Queue()

    def _new_device(self, persistent: bool) -> tinytuya.Device:
        device = tinytuya.Device(*self._args[:3], version=self._args[3])
        device.set_socketTimeout(TIMEOUT)
        device.set_socketRetryLimit(1)
        device.set_socketPersistent(persistent)
        return device

    # --- One-shot read --------------------------------------------------------

    def get_status(self) -> dict[str, Any]:
        """Read all data points (DPs) once, then disconnect. Blocking."""
        device = self._new_device(persistent=False)
        try:
            return _check(device.status()).get("dps", {})
        finally:
            device.close()

    # --- Push: a thread that keeps the connection open -------------------------

    def start(
        self,
        on_dps: Callable[[dict[str, Any]], None],
        on_error: Callable[[DepowError], None],
    ) -> None:
        """Start the thread. Both callbacks are called FROM THAT THREAD."""
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, args=(on_dps, on_error), name="depow", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Ask the thread to stop and wait for it. Blocking (up to a few seconds)."""
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=TIMEOUT * 2)
            self._thread = None

    def send(self, dps: dict[str, Any]) -> None:
        """Queue values to write, e.g. {"150": 16}. Returns at once.

        Only the thread uses the connection: it sends them at its next
        loop, so within RECEIVE_TIMEOUT or so.
        """
        self._commands.put(dps)

    def _run(self, on_dps: Callable, on_error: Callable) -> None:
        """Connect, listen, and reconnect after any failure, until stop().

        Never gives up: on_error() reports the failure, the thread retries.
        """
        backoff = MIN_BACKOFF
        auth_failures = 0  # in a row
        while not self._stop.is_set():
            device = self._new_device(persistent=True)
            # Forget commands left from a lost connection: starting a charge
            # minutes after the click would be a nasty surprise.
            self._commands = queue.Queue()
            try:
                # First a full status: it tells us the connection works
                on_dps(_check(device.status()).get("dps", {}))
                backoff = MIN_BACKOFF
                auth_failures = 0
                self._listen(device, on_dps)
            except InvalidAuth as err:
                auth_failures += 1
                if auth_failures < AUTH_FAILURES_BEFORE_REAUTH:
                    # Most likely a glitch: report it as a lost connection
                    _LOGGER.warning("Key or version refused (%d in a row), retrying: %s", auth_failures, err)
                    on_error(CannotConnect(str(err)))
                else:
                    # Keep retrying anyway: if it was a glitch, it comes back by itself
                    on_error(err)
            except CannotConnect as err:
                _LOGGER.debug("Connection lost: %s", err)
                on_error(err)
            finally:
                device.close()
            # Wait before reconnecting, but wake up at once if stop() is called
            self._stop.wait(backoff)
            backoff = min(backoff * 2, MAX_BACKOFF)

    def _listen(self, device: tinytuya.Device, on_dps: Callable) -> None:
        """Wait for what the charger pushes, until stop() or an error."""
        _LOGGER.debug("Connected to %s, listening", self._args[1])
        device.set_socketTimeout(RECEIVE_TIMEOUT)
        last_status = last_heartbeat = time.monotonic()

        while not self._stop.is_set():
            if self._send_commands(device):
                last_status = -STATUS_INTERVAL  # forces a full status below: read the result back

            message = device.receive()  # None after RECEIVE_TIMEOUT if nothing came
            if message:
                if str(message.get("Err")) in (str(tinytuya.ERR_PAYLOAD), str(tinytuya.ERR_JSON)):
                    _LOGGER.debug("Ignoring an unreadable message: %s", message)
                    continue
                dps = _check(message).get("dps")
                if dps:
                    self._exchanges.debug("Received: %s", dps)
                    on_dps(dps)  # only the DPs that changed

            # With nowait=True, these return None, or an error if the send failed
            now = time.monotonic()
            if now - last_status >= STATUS_INTERVAL:
                self._exchanges.debug("Sent: full status request")
                _check(device.status(nowait=True) or {})  # the answer arrives through receive()
                last_status = last_heartbeat = now
            elif now - last_heartbeat >= HEARTBEAT_INTERVAL:
                _check(device.heartbeat(nowait=True) or {})
                last_heartbeat = now

    def _send_commands(self, device: tinytuya.Device) -> bool:
        """Write everything in the queue. True if something was sent."""
        sent = False
        while not self._commands.empty():
            dps = self._commands.get()
            self._exchanges.debug("Sent: %s", dps)
            _check(device.set_multiple_values(dps, nowait=True) or {})
            sent = True
        return sent

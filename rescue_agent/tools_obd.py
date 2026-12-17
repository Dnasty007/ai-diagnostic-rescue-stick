"""Read-only OBD-II. Codes are explained. Nothing is cleared and nothing is programmed."""

from __future__ import annotations

import json
import re
from typing import Callable

from rescue_agent.devices import check_obd_port
from rescue_agent.proc import ProcResult
from rescue_agent.proc import program_available
from rescue_agent.tools_pc import Context, Tool, _result

Runner = Callable[..., ProcResult]

CODE_RE = re.compile(r"^[PCBU][0-3][0-9A-F]{3}$")


def _misfire(cylinder: int) -> dict:
    return {
        "title": f"Misfire, cylinder {cylinder}",
        "meaning": f"Cylinder {cylinder} is not firing evenly.",
        "checks": [
            f"Swap the coil on cylinder {cylinder} with another cylinder only if you can put it back, and see whether the misfire moves.",
            "Check the plug and the connector on that cylinder.",
        ],
    }


# Plain-language notes for codes a driver is likely to meet. This is not a service manual.
CODES: dict[str, dict] = {
    "P0300": {
        "title": "Random or multiple misfires",
        "meaning": "Several cylinders are not firing evenly.",
        "checks": [
            "Look at the coils and spark plugs for oil or cracks.",
            "With the vehicle parked and the brake set, listen for a vacuum hiss.",
            "If other codes are stored, read those before replacing parts.",
        ],
    },
    "P0301": _misfire(1),
    "P0302": _misfire(2),
    "P0303": _misfire(3),
    "P0304": _misfire(4),
    "P0171": {
        "title": "System too lean, bank 1",
        "meaning": "The engine is getting more air than fuel, or the sensor says it is.",
        "checks": [
            "Inspect vacuum hoses and the intake boot.",
            "A dirty mass-air sensor or a weak fuel pump are common next checks.",
        ],
    },
    "P0172": {
        "title": "System too rich, bank 1",
        "meaning": "The engine is getting more fuel than it should, or the sensor says it is.",
        "checks": [
            "Note whether it smells like fuel and whether it starts hard when hot.",
            "A stuck injector or a sensor that is reporting the wrong air reading are common causes.",
        ],
    },
    "P0420": {
        "title": "Catalyst efficiency below threshold",
        "meaning": "The catalytic converter is not cleaning the exhaust as well as the computer expects.",
        "checks": [
            "Misfires and exhaust leaks upstream of the converter can set this code.",
            "Read the live fuel trims before replacing the converter.",
        ],
    },
    "P0442": {
        "title": "Evaporative emission system, small leak",
        "meaning": "Fuel vapor is escaping, often from the gas cap or a small hose.",
        "checks": ["Remove the gas cap, check the seal, and tighten it until it clicks."],
    },
    "P0455": {
        "title": "Evaporative emission system, large leak",
        "meaning": "A large vapor leak, a loose cap, or a disconnected purge hose.",
        "checks": ["Check the gas cap and look for a loose hose near the canister."],
    },
    "P0128": {
        "title": "Coolant temperature below the thermostat range",
        "meaning": "The engine is staying cooler than it should.",
        "checks": ["The thermostat is the usual cause. Confirm the coolant level only when the engine is cold."],
    },
    "P0113": {
        "title": "Intake air temperature sensor, high input",
        "meaning": "The air-temperature signal is out of range, often an open circuit.",
        "checks": ["Inspect the sensor connector for a pushed-out pin or a broken wire."],
    },
    "P0118": {
        "title": "Engine coolant temperature sensor, high input",
        "meaning": "The coolant-temperature signal is out of range.",
        "checks": ["Check the connector and compare the reading with a cold engine. Do this with the engine off."],
    },
    "P0135": {
        "title": "O2 sensor heater circuit, bank 1 sensor 1",
        "meaning": "The heater inside the upstream oxygen sensor is not drawing the expected current.",
        "checks": ["Inspect the sensor connector and the fuse for the heater circuit."],
    },
    "P0401": {
        "title": "Exhaust gas recirculation, insufficient flow",
        "meaning": "The EGR passage is not flowing as much as the computer expects.",
        "checks": ["Carbon in the passage is a common cause. Cleaning it is mechanical work."],
    },
    "P0500": {
        "title": "Vehicle speed sensor",
        "meaning": "The computer is not seeing a credible speed signal.",
        "checks": ["The speedometer behavior is a clue. Inspect the sensor connector before replacing the sensor."],
    },
    "P0520": {
        "title": "Engine oil pressure sensor or switch",
        "meaning": "The oil-pressure signal is implausible. This can be the sensor, or it can be real oil pressure.",
        "checks": [
            "If the oil light is on, do not keep driving. Check the oil level with the engine off and the vehicle parked.",
        ],
    },
    "P0562": {
        "title": "System voltage low",
        "meaning": "The electrical system voltage is below what the computer expects.",
        "checks": [
            "With the engine off, look at the battery posts and the main ground for looseness or corrosion.",
            "A weak battery, a loose belt, or a failing alternator are the usual causes.",
            "Measure at the battery with a meter. Do not jump the alternator field terminal.",
        ],
    },
    "P0563": {
        "title": "System voltage high",
        "meaning": "The charging voltage is higher than it should be.",
        "checks": ["A regulator fault can overcharge the battery. Check the voltage at the posts with a meter."],
    },
    "P0700": {
        "title": "Transmission control system request",
        "meaning": "The transmission controller stored its own code and asked the engine light to come on.",
        "checks": ["Read the transmission codes next. This code alone does not name the failed part."],
    },
    "U0100": {
        "title": "Lost communication with the engine control module",
        "meaning": "A module that should answer on the vehicle network did not.",
        "checks": [
            "Check power and ground to the module, and look for a damaged connector.",
            "Use a high-impedance meter. A test light on a data wire can disturb the network.",
        ],
    },
    "C0035": {
        "title": "Left front wheel speed sensor",
        "meaning": "The brake controller does not trust the left front wheel-speed signal.",
        "checks": ["Inspect the sensor and the tone ring for rust or a broken wire. ABS and traction control may be off."],
    },
}


def obd_tools(ctx: Context) -> list[Tool]:
    return [
        Tool(
            "obd_ports",
            "List serial ports that might be an ELM327-style USB adapter. Does not connect yet.",
            False,
            lambda args: obd_ports(ctx),
            lambda args: None,
        ),
        Tool(
            "obd_read",
            "Read trouble codes, freeze-frame code, voltage, rpm, coolant, and fuel trims. Never clears codes. Optional argument port is COM3 or /dev/ttyUSB0.",
            False,
            lambda args: obd_read(ctx, args),
            lambda args: _validate_port(args),
        ),
        Tool(
            "obd_explain",
            "Explain one stored code such as P0420 from the local notes. Argument code.",
            False,
            lambda args: obd_explain(args),
            lambda args: _validate_code(args),
        ),
    ]


def obd_library_installed() -> bool:
    try:
        import obd  # type: ignore  # noqa: F401
    except Exception:
        return False
    return True


def _validate_port(args: dict) -> None:
    check_obd_port(None if args.get("port") is None else str(args.get("port")))


def _validate_code(args: dict) -> None:
    if "code" not in args:
        raise ValueError("Name a code such as P0562.")
    _canon_code(str(args["code"]))


def _canon_code(code: str) -> str:
    text = code.strip().upper().replace(" ", "")
    if not CODE_RE.fullmatch(text):
        raise ValueError("A code looks like P0300, C0035, B1234, or U0100.")
    return text


def obd_explain(args: dict) -> dict:
    code = _canon_code(str(args["code"]))
    known = CODES.get(code)
    family = _family(code)
    data = {"code": code, "family": family, "known": known}
    if known:
        checks = " ".join(known["checks"])
        summary = f"{code}: {known['title']}. {known['meaning']} {checks}"
    else:
        summary = (
            f"{code} is a {family['system']} code. {family['scope']} "
            "The stick does not have a local note for this exact number. The vehicle maker's service information names the test."
        )
    summary += " Nothing was cleared."
    return _result(True, summary, data)


def _family(code: str) -> dict:
    system = {"P": "powertrain", "C": "chassis", "B": "body", "U": "network"}.get(code[0], "unknown")
    generic = code[1] in {"0", "2"}
    scope = "It is a standard code." if generic else "The second character says the vehicle maker defined this one."
    return {"system": system, "scope": scope, "generic": generic}


def obd_ports(ctx: Context) -> dict:
    ports = _list_ports(ctx)
    interesting = [row for row in ports if _looks_like_adapter(row)]
    if not ports:
        return _result(False, "No serial ports were found. Plug the adapter into this computer's USB port, not the car's media USB port.", [])
    summary = f"Found {len(ports)} serial port(s)."
    if interesting:
        summary += " Likely adapters: " + ", ".join(row.get("device", "") for row in interesting) + "."
    else:
        summary += " None of the names look like a common ELM327 USB chip."
    summary += " Diagnosis uses the OBD-II connector under the dash."
    return _result(True, summary, ports)


def obd_read(ctx: Context, args: dict) -> dict:
    port = check_obd_port(None if args.get("port") is None else str(args.get("port")))
    banner = "Read only. Codes were not cleared. The adapter belongs on the OBD-II connector, with the vehicle parked and the brake set."
    if not obd_library_installed():
        return _result(
            False,
            banner + " The optional Python OBD library is not installed, so codes cannot be read yet. PC diagnostics still work. See requirements-obd.txt.",
            {"library": False, "port": port},
        )
    import obd  # type: ignore

    try:
        connection = obd.OBD(portstr=port, fast=False, timeout=8)
    except Exception as exc:
        return _result(False, banner + f" Could not open the adapter: {exc}", {"port": port})
    if not connection.is_connected():
        connection.close()
        return _result(False, banner + " The adapter did not connect. Confirm it is an ELM327-style USB device on the OBD-II port and the ignition is on.", {"port": port})
    try:
        data = {
            "port": str(getattr(connection, "port_name", port)),
            "voltage": _query(connection, "ELM_VOLTAGE"),
            "status": _query(connection, "STATUS"),
            "dtcs": _query(connection, "GET_DTC"),
            "freeze": _query(connection, "FREEZE_DTC"),
            "rpm": _query(connection, "RPM"),
            "coolant_temp": _query(connection, "COOLANT_TEMP"),
            "engine_load": _query(connection, "ENGINE_LOAD"),
            "short_fuel_trim_1": _query(connection, "SHORT_FUEL_TRIM_1"),
            "long_fuel_trim_1": _query(connection, "LONG_FUEL_TRIM_1"),
            "module_voltage": _query(connection, "CONTROL_MODULE_VOLTAGE"),
            "throttle": _query(connection, "THROTTLE_POS"),
        }
    finally:
        connection.close()
    return _result(True, banner, data)


def _query(connection, name: str):
    import obd  # type: ignore

    command = getattr(obd.commands, name, None)
    if command is None:
        return None
    try:
        response = connection.query(command)
    except Exception as exc:
        return {"error": str(exc)}
    if response is None or response.is_null():
        return None
    value = response.value
    if isinstance(value, list):
        rows = []
        for item in value:
            if isinstance(item, tuple) and len(item) >= 1:
                rows.append({"code": str(item[0]), "description": str(item[1]) if len(item) > 1 else ""})
            else:
                rows.append(str(item))
        return rows
    return str(value)


def _list_ports(ctx: Context) -> list[dict]:
    try:
        from serial.tools import list_ports  # type: ignore

        return [{"device": port.device, "description": port.description or "", "hwid": port.hwid or ""} for port in list_ports.comports()]
    except Exception:
        pass
    if ctx.host == "windows":
        if not program_available("powershell"):
            return []
        script = r"@(Get-CimInstance Win32_SerialPort | Select-Object DeviceID, Name, PNPDeviceID) | ConvertTo-Json -Depth 3"
        result = ctx.runner(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            timeout=20,
            kill_on_timeout=True,
        )
        if not result.stdout.strip():
            return []
        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError:
            return []
        if isinstance(data, dict):
            data = [data]
        rows = []
        for item in data:
            rows.append(
                {
                    "device": str(item.get("DeviceID") or ""),
                    "description": str(item.get("Name") or ""),
                    "hwid": str(item.get("PNPDeviceID") or ""),
                }
            )
        return rows
    rows = []
    import glob

    for pattern in ("/dev/ttyUSB*", "/dev/ttyACM*", "/dev/cu.usbserial*", "/dev/cu.wchusbserial*"):
        for path in sorted(glob.glob(pattern)):
            rows.append({"device": path, "description": "", "hwid": ""})
    return rows


def _looks_like_adapter(row: dict) -> bool:
    text = " ".join([row.get("device", ""), row.get("description", ""), row.get("hwid", "")]).lower()
    needles = ("elm", "obd", "ch340", "cp210", "ftdi", "usb serial", "1a86", "0403")
    return any(needle in text for needle in needles)

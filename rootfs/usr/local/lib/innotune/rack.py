#!/usr/bin/python3
"""Read the InnoRack relay hardware and maintain the original web status files."""

import ctypes
import fcntl
import math
from pathlib import Path
import signal
import struct
import sys
import tempfile
import time

STATUS = Path("/opt/innotune/settings/gpio")
CONTROL = Path("/etc/innotune")
RUNTIME = Path("/run/innotune-rack")
ARMED = CONTROL / "rack-relay-enabled"
REQUEST = CONTROL / "rack-fan-request"
CPU_TEMP = Path("/sys/class/thermal/thermal_zone0/temp")
CODING_PINS = (12, 15, 29)
FAN_PIN = 32
MIN_FAN_RUN_SECONDS = 5 * 60


def publish(path, value):
    value = str(value)
    if path.exists() and path.read_text() == value:
        return
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(value)
            file.close()
            temporary.chmod(0o644)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


class GPIO:
    def __init__(self):
        self.lib = ctypes.CDLL("libwiringPi.so")
        if self.lib.wiringPiSetupPhys() != 0:
            raise RuntimeError("WiringPi initialization failed")
        self.driving = False
        self.value = None
        for pin in CODING_PINS:
            self.lib.pinMode(pin, 0)  # INPUT
            self.lib.pullUpDnControl(pin, 1)  # PUD_DOWN

    def coding(self):
        return sum(self.lib.digitalRead(pin) << bit for bit, pin in enumerate(CODING_PINS))

    def set_fan(self, value):
        if value is None:
            if self.driving:
                self.lib.pinMode(FAN_PIN, 0)
                self.lib.pullUpDnControl(FAN_PIN, 1)
            self.driving = False
        elif not self.driving or self.value != value:
            self.lib.digitalWrite(FAN_PIN, value)
            if not self.driving:
                self.lib.pinMode(FAN_PIN, 1)  # OUTPUT
                self.driving = True
        self.value = value


class Sensor:
    def __init__(self):
        self.device = None

    def read(self):
        from sensor import SHT20

        try:
            if self.device is None:
                self.device = SHT20(1, 0x40)
            humidity, temp = self.device.all()
            return math.ceil(temp.C), math.ceil(humidity.RH)
        except (OSError, struct.error, ValueError):
            self.device = None
            return None, None


def cpu_temperature():
    try:
        return int(CPU_TEMP.read_text())
    except (OSError, ValueError):
        return None


def automatic_demand(cpu, sensor, running):
    if cpu is None:
        return 1
    if cpu >= 65000 or (sensor is not None and sensor >= 55):
        return 1
    if cpu <= 60000 and (sensor is None or sensor <= 50):
        return 0
    return running


def relay_output(armed, code, previous_code, manual, requested, cpu, sensor, running):
    if not armed or code != 1 or previous_code != 1:
        return None
    return requested if manual else automatic_demand(cpu, sensor, running)


def get_request():
    if not REQUEST.exists():
        return 0, 0
    manual, requested = REQUEST.read_text().split(";")
    if manual not in ("0", "1") or requested not in ("0", "1"):
        raise ValueError("Invalid relay fan request")
    return int(manual), int(requested)


def require_relay():
    if not ARMED.is_file() or (STATUS / "coding").read_text() != "1":
        raise SystemExit("Relay control requires rack coding 1 and commissioning")


def set_request(action, value):
    require_relay()
    if value not in ("0", "1"):
        raise SystemExit("Relay fan accepts only 0 or 1")
    value = int(value)
    with (RUNTIME / "request.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        manual, requested = get_request()
        if action == "fanoperation":
            if manual != value:
                manual = value
                requested = int((STATUS / "fan_options").read_text().split(";")[2])
        elif manual:
            requested = value
        else:
            raise SystemExit("Select manual mode before changing relay state")
        publish(REQUEST, f"{manual};{requested}")
        # Also accommodate the previous monitor until the next regular boot.
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            status = (STATUS / "fan_options").read_text()
            applied_mode, _, applied_value = status.split(";")
            if applied_mode == str(manual) and (not manual or applied_value == str(requested)):
                print(status, flush=True)
                return
            time.sleep(0.05)
        raise SystemExit("Rack service has not yet applied the request")


def monitor():
    gpio = GPIO()
    sensor = Sensor()
    previous_code = None
    online = None
    temp = None
    next_sensor = 0
    fan_on_until = 0
    try:
        while True:
            code = gpio.coding()
            if code != previous_code:
                print(f"Rack coding: {code}", flush=True)
            publish(STATUS / "coding", code)
            now = time.monotonic()
            if now >= next_sensor:
                next_sensor = now + 5
                temp, hum = sensor.read()
                valid = temp is not None
                if valid != online:
                    print(f"SHT20 {'online' if valid else 'unavailable'} on I2C bus 1 at 0x40", flush=True)
                online = valid
                if not valid:
                    publish(STATUS / "sensor_online", 0)
                publish(STATUS / "sensor_temp", temp if valid else -1)
                publish(STATUS / "sensor_hum", hum if valid else -1)
                if valid:
                    publish(STATUS / "sensor_online", 1)

            armed = ARMED.is_file()
            manual, requested = get_request() if armed and code == 1 else (0, 0)
            # At startup inside the hysteresis band, keep ventilation on.
            running = gpio.value if gpio.value is not None else 1
            value = relay_output(armed, code, previous_code, manual, requested,
                                 cpu_temperature(), temp, running)
            if value == 0 and not manual and gpio.value == 1 and time.monotonic() < fan_on_until:
                value = 1
            if value != gpio.value:
                print(f"Relay output: {value if value is not None else 'released'}", flush=True)
                gpio.set_fan(value)
                if value == 1:
                    fan_on_until = time.monotonic() + MIN_FAN_RUN_SECONDS
            publish(STATUS / "fan_options", f"{manual};0;{value or 0}")
            previous_code = code
            time.sleep(0.2)
    finally:
        gpio.set_fan(None)
        publish(STATUS / "sensor_online", 0)


def terminate(_signal, _frame):
    raise SystemExit(0)


if __name__ == "__main__":
    if sys.argv[1:] == ["monitor"]:
        signal.signal(signal.SIGTERM, terminate)
        monitor()
    elif len(sys.argv) == 3 and sys.argv[1] in ("fanoperation", "fanstate"):
        set_request(*sys.argv[1:])
    else:
        raise SystemExit("Usage: innotune-rack.py monitor | fanoperation 0/1 | fanstate 0/1")

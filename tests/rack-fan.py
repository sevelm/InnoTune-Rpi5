"""Check the rack monitor with a simulated clock, relay and temperature sensors."""
from contextlib import ExitStack, redirect_stdout
from dataclasses import dataclass
import io
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'rootfs/usr/local/lib/innotune'))
if sys.platform == 'win32':
    # Only the manual web request handler needs this Linux module.
    with patch.dict(sys.modules, fcntl=SimpleNamespace()):
        import rack
else:
    import rack


@dataclass
class Sample:
    time: float
    expected: int | None
    cpu: int | None = 60000
    sensor: int | None = 50
    manual: bool = False
    requested: int = 0
    code: int = 1
    armed: bool = True


class RackFan(unittest.TestCase):
    def run_monitor(self, *samples):
        readings = iter(samples)
        outputs = []
        current = None

        def next_code():
            nonlocal current
            current = next(readings)
            return current.code

        gpio = SimpleNamespace(value=None, coding=next_code)
        gpio.set_fan = lambda value: setattr(gpio, 'value', value)
        sensor = SimpleNamespace(read=lambda: (current.sensor, 40))
        clock = SimpleNamespace(monotonic=lambda: current.time,
                                sleep=lambda _: outputs.append(gpio.value))
        armed = SimpleNamespace(is_file=lambda: current.armed)
        with ExitStack() as stack:
            stack.enter_context(patch.multiple(
                rack, GPIO=lambda: gpio, Sensor=lambda: sensor, time=clock, ARMED=armed,
                cpu_temperature=lambda: current.cpu, get_request=lambda: (current.manual, current.requested),
                publish=lambda path, value: None))
            stack.enter_context(redirect_stdout(io.StringIO()))
            with self.assertRaises(StopIteration):
                rack.monitor()
        self.assertEqual(outputs, [sample.expected for sample in samples])

    def test_from_each_start_until_both_sensors_are_cool(self):
        self.run_monitor(
            Sample(0, None), Sample(1, 0), Sample(10, 1, cpu=65000),
            Sample(15, 1), Sample(309.9, 1), Sample(310, 0),
            Sample(320, 1, sensor=55), Sample(325, 1),
            Sample(620, 1, cpu=62000), Sample(625, 1, sensor=55),
            Sample(630, 1, sensor=51), Sample(635, 0))

    def test_without_external_sensor_and_after_manual_stop(self):
        self.run_monitor(
            Sample(0, None, sensor=None), Sample(1, 0, sensor=None),
            Sample(10, 1, sensor=None, cpu=65000), Sample(11, 0, sensor=None, manual=True),
            Sample(20, 1, cpu=65000, sensor=None), Sample(310, 1, sensor=None),
            Sample(319.9, 1, sensor=None), Sample(320, 0, sensor=None))

    def test_restart_in_hysteresis_band_and_unreadable_cpu(self):
        self.run_monitor(
            Sample(0, None, cpu=61000), Sample(1, 1, cpu=61000), Sample(6, 1),
            Sample(300, 1), Sample(301, 0), Sample(310, 1, cpu=None),
            Sample(609, 1), Sample(610, 1, cpu=None), Sample(611, 0))

    def test_rack_interlocks_override_minimum_run_time(self):
        self.run_monitor(
            Sample(0, None), Sample(1, 0), Sample(10, 1, sensor=55),
            Sample(12, None, code=0), Sample(15, None), Sample(20, 1, sensor=55),
            Sample(21, None, armed=False), Sample(30, 0))


if __name__ == '__main__':
    unittest.main()

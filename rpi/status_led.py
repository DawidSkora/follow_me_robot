"""Status LED on a GPIO pin (default GPIO26, header pin 37), driven via libgpiod.

Patterns:
    off            - program not running (crashed / stopped)
    slow blink     - STARTING: loading model, opening camera / UART
    fast blink     - IDLE: algorithm running, nobody detected (car stopped)
    solid on       - TRACKING: a person is detected

LED failures never stop the robot: if the GPIO cannot be opened, a warning is
printed and the LED becomes a no-op.
"""
import threading
from enum import Enum

DEFAULT_CHIP = "/dev/gpiochip0"  # RP1 header GPIOs on the Raspberry Pi 5
DEFAULT_PIN = 26


class LedState(Enum):
    OFF = (0.0, 1.0)        # (on_time, off_time) in seconds
    STARTING = (0.5, 0.5)
    IDLE = (0.1, 0.1)
    TRACKING = (1.0, 0.0)


class StatusLed:
    def __init__(self, pin=DEFAULT_PIN, chip=DEFAULT_CHIP):
        self._state = LedState.OFF
        self._changed = threading.Event()
        self._stop = threading.Event()
        self._request = None
        self._pin = pin
        try:
            import gpiod
            from gpiod.line import Direction, Value
            self._on, self._off = Value.ACTIVE, Value.INACTIVE
            self._request = gpiod.request_lines(
                chip,
                consumer="follow_me_status",
                config={pin: gpiod.LineSettings(direction=Direction.OUTPUT,
                                                output_value=Value.INACTIVE)},
            )
        except Exception as e:  # missing lib, busy line, no permission...
            print(f"WARNING: status LED on GPIO{pin} disabled: {e}", flush=True)
            return
        self._thread = threading.Thread(target=self._run, name="status-led", daemon=True)
        self._thread.start()

    def set(self, state: LedState):
        if state is not self._state:
            self._state = state
            self._changed.set()

    def close(self):
        if self._request is None:
            return
        self._stop.set()
        self._changed.set()
        self._thread.join(timeout=1)
        try:
            self._write(False)
        finally:
            self._request.release()
            self._request = None

    def _write(self, on):
        self._request.set_value(self._pin, self._on if on else self._off)

    def _run(self):
        while not self._stop.is_set():
            self._changed.clear()
            on_time, off_time = self._state.value
            if on_time > 0:
                self._write(True)
                if off_time == 0:  # solid: hold until the state changes
                    self._changed.wait()
                    continue
                if self._changed.wait(on_time):
                    continue
            self._write(False)
            self._changed.wait(off_time)

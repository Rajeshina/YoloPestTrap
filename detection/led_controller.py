"""
detection/led_controller.py
----------------------------
Controls the physical indicator LED for bad bug detections.
Uses Broadcom pin 23 (physical pin 16).
Gracefully falls back to mock logging if RPi.GPIO is not available.
"""
from __future__ import annotations

import logging
import threading
import time

logger = logging.getLogger(__name__)

# Try importing RPi.GPIO. Fall back to simulation if not available.
try:
    import RPi.GPIO as GPIO
    _GPIO_AVAILABLE = True
except ImportError:
    _GPIO_AVAILABLE = False
    logger.warning("RPi.GPIO not available. LED controller will run in MOCK/SIMULATION mode.")


class LEDController:
    def __init__(self, pin: int = 23) -> None:
        self.pin = pin
        self.is_active = False
        self._glow_thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._lock = threading.Lock()

        if _GPIO_AVAILABLE:
            try:
                # We use BCM (Broadcom) numbering. Pin 23 corresponds to physical pin 16.
                GPIO.setwarnings(False)
                GPIO.setmode(GPIO.BCM)
                GPIO.setup(self.pin, GPIO.OUT)
                GPIO.output(self.pin, GPIO.LOW)
                logger.info("GPIO LED initialized on BCM pin %d (physical pin 16)", self.pin)
            except Exception as e:
                logger.error("Failed to initialize GPIO: %s. Reverting to mock mode.", e)
                # Mark as unavailable for this session
                globals()["_GPIO_AVAILABLE"] = False
        else:
            logger.info("Mock LED initialized on BCM pin %d", self.pin)

    def turn_on(self) -> None:
        """Turn the LED on immediately."""
        with self._lock:
            self._stop_glow_thread()
            self._set_led_state(True)

    def turn_off(self) -> None:
        """Turn the LED off immediately."""
        with self._lock:
            self._stop_glow_thread()
            self._set_led_state(False)

    def glow_for_duration(self, duration: float = 3.0) -> None:
        """
        Turn the LED on for a specified duration in a background thread.
        If a new glow request comes in, it will extend/reset the duration.
        """
        with self._lock:
            self._stop_glow_thread()
            self._stop_event.clear()
            self._glow_thread = threading.Thread(
                target=self._glow_worker,
                args=(duration,),
                daemon=True,
                name="LEDGlowThread"
            )
            self._glow_thread.start()

    def _glow_worker(self, duration: float) -> None:
        self._set_led_state(True)
        # Sleep in small increments to respond quickly to shutdown/cancel events
        start_time = time.time()
        while time.time() - start_time < duration:
            if self._stop_event.is_set():
                break
            time.sleep(0.1)
        self._set_led_state(False)

    def _stop_glow_thread(self) -> None:
        if self._glow_thread and self._glow_thread.is_alive():
            self._stop_event.set()
            self._glow_thread.join(timeout=1.0)
        self._glow_thread = None

    def _set_led_state(self, on: bool) -> None:
        self.is_active = on
        if _GPIO_AVAILABLE:
            try:
                GPIO.output(self.pin, GPIO.HIGH if on else GPIO.LOW)
            except Exception as e:
                logger.error("Failed to write to GPIO pin %d: %s", self.pin, e)
        else:
            logger.info("[LED MOCK] Pin %d is now %s", self.pin, "ON (GLOWING)" if on else "OFF")

    def cleanup(self) -> None:
        """Clean up GPIO settings on exit."""
        self.turn_off()
        if _GPIO_AVAILABLE:
            try:
                GPIO.cleanup(self.pin)
                logger.info("GPIO pin %d cleaned up.", self.pin)
            except Exception as e:
                logger.error("Error cleaning up GPIO: %s", e)

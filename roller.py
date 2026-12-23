"""Controlled, finite batch roller. No automatic reconnect/retries."""
from dataclasses import dataclass
from threading import Event
import math

COMMANDS = ("$wa", "$ha", "$ma", "$wg", "$hg", "$mg", "$w", "$h", "$m")

@dataclass(frozen=True)
class RollBatch:
    command: str
    count: int
    delay: float

    @classmethod
    def parse(cls, command: str, count: str, delay: str):
        command = command.strip()
        if command not in COMMANDS:
            raise ValueError("Choose a supported Mudae text roll command.")
        try:
            n = int(count)
            seconds = float(delay)
        except (TypeError, ValueError, OverflowError):
            raise ValueError("Roll count and delay must be numeric.") from None
        if not 1 <= n <= 100:
            raise ValueError("Roll count must be between 1 and 100.")
        if not math.isfinite(seconds) or not 2 <= seconds <= 60:
            raise ValueError("Delay must be between 2 and 60 seconds.")
        return cls(command, n, seconds)

def run_batch(batch: RollBatch, cancel: Event, ready, send, report, test_mode=False):
    """Report successful sends or dry-run actions. Stop at first error.
    Returns (number of completed iterations, outcome).
    """
    completed = 0
    for _ in range(batch.count):
        if cancel.is_set():
            return completed, "Stopped"
        if not test_mode and not ready():
            return completed, "Monitoring disconnected"
        if not test_mode:
            try:
                sent = send(batch.command)
            except Exception as exc:
                return completed, f"Send failed: {exc}" if getattr(exc, "code", None) else "Send failed; no retry"
            if not sent:
                return completed, "Stopped before send"
        completed += 1
        report(completed)
        if completed < batch.count and cancel.wait(batch.delay):
            return completed, "Stopped"
    return completed, "Completed"

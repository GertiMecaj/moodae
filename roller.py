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

# The interval is anchored to batch START time, not batch completion.
HOUR_SECONDS = 3600.0

def run_schedule(batch: RollBatch, cancel: Event, ready, send, report, completed_batch,
                 countdown, test_mode=False, repeat_hourly=False, clock=None,
                 interval=HOUR_SECONDS):
    """Run once or repeat a finite batch hourly until cancelled.

    report(cycle, n) reports per-batch progress; completed_batch(cycle, n) reports
    a finished batch; countdown(seconds, next_cycle) updates waiting status.
    Return (total sends/simulations, completed batches, outcome).
    A long pause never generates a catch-up burst or overlaps batches.
    """
    import time
    clock = time.monotonic if clock is None else clock
    if interval<=0:
        raise ValueError("Repeat interval must be positive")
    cycle=0
    total=0
    done=0
    next_start=clock()
    while True:
        if cancel.is_set():
            return total,done,"Stopped"
        if not test_mode and not ready():
            return total,done,"Monitoring disconnected"
        cycle+=1
        n,outcome=run_batch(batch,cancel,ready,send,
                            lambda progress:report(cycle,progress),test_mode)
        total+=n
        if outcome!="Completed":
            return total,done,outcome
        done+=1
        completed_batch(cycle,n)
        if not repeat_hourly:
            return total,done,"Completed"
        next_start+=interval
        now=clock()
        # If the preceding batch occupied an entire interval, skip missed slots.
        if next_start<=now:
            next_start+=(math.floor((now-next_start)/interval)+1)*interval
        while True:
            if cancel.is_set():
                return total,done,"Stopped"
            if not test_mode and not ready():
                return total,done,"Monitoring disconnected"
            remaining=next_start-clock()
            if remaining<=0:
                # A suspended computer can resume hours later. Skip expired slots
                # and wait for the next one, rather than catch up with extra rolls.
                if -remaining>60:
                    now=clock()
                    next_start+=(math.floor((now-next_start)/interval)+1)*interval
                    continue
                break
            countdown(math.ceil(remaining),cycle+1)
            if cancel.wait(min(1.0, remaining)):
                return total,done,"Stopped"

"""Bounded single-worker claim queue. No artificial delay or automatic retries."""
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore, Event

class ImmediateClaims:
    def __init__(self, capacity=4):
        self._pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix="mudae-claim")
        self._slots=BoundedSemaphore(capacity)
        self._closed=Event()

    def submit(self, fn):
        if self._closed.is_set() or not self._slots.acquire(blocking=False):
            return False
        def work():
            try:
                if not self._closed.is_set():
                    fn()
            finally:
                self._slots.release()
        try:
            self._pool.submit(work)
        except RuntimeError:
            self._slots.release()
            return False
        return True

    def close(self):
        self._closed.set()
        self._pool.shutdown(wait=False,cancel_futures=True)

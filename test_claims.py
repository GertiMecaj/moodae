import unittest
from threading import Event
from claims import ImmediateClaims

class ClaimQueueTests(unittest.TestCase):
    def test_first_job_runs_without_a_deliberate_delay(self):
        queue=ImmediateClaims()
        try:
            done=Event()
            self.assertTrue(queue.submit(done.set))
            self.assertTrue(done.wait(1))
        finally:
            queue.close()

    def test_serial_order_without_duplicate_concurrent_actions(self):
        queue=ImmediateClaims()
        started=Event()
        release=Event()
        second=Event()
        try:
            def first():
                started.set()
                release.wait(2)
            self.assertTrue(queue.submit(first))
            self.assertTrue(started.wait(1))
            self.assertTrue(queue.submit(second.set))
            self.assertFalse(second.is_set())
            release.set()
            self.assertTrue(second.wait(1))
        finally:
            release.set()
            queue.close()

    def test_queue_is_bounded(self):
        queue=ImmediateClaims(capacity=1)
        started=Event(); release=Event()
        try:
            self.assertTrue(queue.submit(lambda:(started.set(),release.wait(2))))
            self.assertTrue(started.wait(1))
            self.assertFalse(queue.submit(lambda:None))
        finally:
            release.set()
            queue.close()

    def test_closed_queue_rejects_work(self):
        queue=ImmediateClaims()
        queue.close()
        self.assertFalse(queue.submit(lambda:None))

if __name__=="__main__": unittest.main()

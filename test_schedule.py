import unittest
from unittest.mock import Mock
from roller import RollBatch, run_schedule

class SimClock:
    def __init__(self):
        self.t=0.0
        self.cancelled=False
        self.jump=None
    def clock(self): return self.t
    def is_set(self): return self.cancelled
    def set(self): self.cancelled=True
    def wait(self, seconds):
        if self.cancelled:
            return True
        if self.jump is not None:
            self.t+=self.jump
            self.jump=None
        else:
            self.t+=seconds
        return self.cancelled

class HourlyScheduleTests(unittest.TestCase):
    def setUp(self):
        self.clock=SimClock()
        self.progress=Mock()
        self.batch_done=Mock()
        self.waiting=Mock()
        self.send=Mock(return_value=True)
        self.ready=Mock(return_value=True)

    def run_schedule(self,batch,repeat=True,**opts):
        args=dict(batch=batch,cancel=self.clock,ready=self.ready,send=self.send,
                  report=self.progress,completed_batch=self.batch_done,countdown=self.waiting,
                  repeat_hourly=repeat,clock=self.clock.clock,interval=10)
        args.update(opts)
        return run_schedule(**args)

    def test_one_shot(self):
        result=self.run_schedule(RollBatch("$wa",3,2),repeat=False)
        self.assertEqual(result,(3,1,"Completed"))
        self.waiting.assert_not_called()
        self.assertEqual(self.send.call_count,3)

    def test_repeat_anchored_to_start_not_completion(self):
        times=[]
        self.send.side_effect=lambda command:(times.append(self.clock.t) or True)
        def progress(cycle,n):
            if cycle==2 and n==2:
                self.clock.set()
        result=self.run_schedule(RollBatch("$wa",2,2),report=progress)
        self.assertEqual(times,[0.0,2.0,10.0,12.0])
        self.assertEqual(result,(4,2,"Stopped"))
        self.waiting.assert_any_call(8,2)

    def test_cancel_wait_prevents_another_batch(self):
        def countdown(seconds,cycle):
            self.clock.set()
        result=self.run_schedule(RollBatch("$wa",1,2),countdown=countdown)
        self.assertEqual(result,(1,1,"Stopped"))
        self.send.assert_called_once()

    def test_disconnect_during_hour_wait(self):
        result=self.run_schedule(RollBatch("$wa",1,2),ready=lambda:self.clock.t<3)
        self.assertEqual(result,(1,1,"Monitoring disconnected"))
        self.send.assert_called_once()

    def test_error_stops_schedule(self):
        self.send.side_effect=RuntimeError("synthetic")
        result=self.run_schedule(RollBatch("$wa",1,2))
        self.assertEqual(result,(0,0,"Send failed; no retry"))
        self.waiting.assert_not_called()
        self.send.assert_called_once()

    def test_sleep_does_not_catch_up_missed_batches(self):
        times=[]
        self.send.side_effect=lambda command:(times.append(self.clock.t) or True)
        self.clock.jump=10820
        def progress(cycle,n):
            if cycle==2:
                self.clock.set()
        result=self.run_schedule(RollBatch("$wa",1,2),interval=3600,report=progress)
        self.assertEqual(times,[0.0,14400.0])
        self.assertEqual(result,(2,2,"Stopped"))

    def test_test_mode_simulates_without_network(self):
        def progress(cycle,n):
            if cycle==2: self.clock.set()
        result=self.run_schedule(RollBatch("$wa",1,2),test_mode=True,
                                 ready=lambda:False,report=progress)
        self.assertEqual(result,(2,2,"Stopped"))
        self.send.assert_not_called()

if __name__=="__main__": unittest.main()

import unittest
from threading import Event
from unittest.mock import Mock
from roller import RollBatch, run_batch
from discord_link import APIError, DiscordLink

class NoWait(Event):
    def wait(self, timeout=None):
        return self.is_set()

class RollBatchTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(RollBatch.parse("$wa","10","3"),RollBatch("$wa",10,3.0))

    def test_reject_out_of_range(self):
        for command,count,delay in [("$foo","1","2"),("$wa","0","2"),("$wa","101","2"),
                                    ("$wa","1","1"),("$wa","1","nan"),("$wa","1","inf")]:
            with self.subTest(command=command,count=count,delay=delay):
                with self.assertRaises(ValueError):
                    RollBatch.parse(command,count,delay)

    def test_dry_run_does_not_contact_discord(self):
        send=Mock()
        report=Mock()
        result=run_batch(RollBatch("$wa",3,2),NoWait(),lambda:False,send,report,test_mode=True)
        self.assertEqual(result,(3,"Completed"))
        send.assert_not_called()
        self.assertEqual(report.call_count,3)

    def test_bounded_live_batch(self):
        send=Mock(return_value=True)
        result=run_batch(RollBatch("$ma",3,2),NoWait(),lambda:True,send,Mock())
        self.assertEqual(result,(3,"Completed"))
        self.assertEqual(send.call_count,3)
        send.assert_called_with("$ma")

    def test_stops_on_offline_gateway(self):
        send=Mock()
        result=run_batch(RollBatch("$wa",5,2),NoWait(),lambda:False,send,Mock())
        self.assertEqual(result,(0,"Monitoring disconnected"))
        send.assert_not_called()

    def test_cancel_mid_batch(self):
        cancel=NoWait()
        send=Mock(return_value=True)
        result=run_batch(RollBatch("$wa",9,2),cancel,lambda:True,send,lambda n:cancel.set())
        self.assertEqual(result,(1,"Stopped"))
        send.assert_called_once()

    def test_no_retry_on_error(self):
        send=Mock(side_effect=APIError(429))
        result=run_batch(RollBatch("$wa",10,2),NoWait(),lambda:True,send,Mock())
        send.assert_called_once()
        self.assertEqual(result[0],0)
        self.assertTrue(result[1].startswith("Send failed: Discord returned HTTP 429"))

    def test_disconnect_mid_batch(self):
        ready=Mock(side_effect=[True,False])
        send=Mock(return_value=True)
        result=run_batch(RollBatch("$wa",3,2),NoWait(),ready,send,Mock())
        self.assertEqual(result,(1,"Monitoring disconnected"))
        send.assert_called_once()

class TransportTests(unittest.TestCase):
    def setUp(self):
        self.link=DiscordLink("offline-placeholder-not-a-credential")
        self.link.request=Mock()

    def test_roll_cannot_send_when_disconnected(self):
        self.assertFalse(self.link.send_roll("123","$wa"))
        self.link.request.assert_not_called()

    def test_only_roll_commands(self):
        self.link._ready.set()
        with self.assertRaises(ValueError):
            self.link.send_roll("123","@everyone")
        self.link.request.assert_not_called()

    def test_text_message_and_no_mentions(self):
        self.link._ready.set()
        self.link.request.return_value={"id":"1"}
        self.assertTrue(self.link.send_roll("123","$ha"))
        self.link.request.assert_called_once_with("/channels/123/messages","POST",{"content":"$ha","allowed_mentions":{"parse":[]}})

    def test_load_only_text_channels(self):
        self.link.request.return_value=[{"id":"1","type":0,"name":"mudae"},{"id":"2","type":2,"name":"voice"},{"id":"3","type":5,"name":"news"}]
        self.assertEqual([x["id"] for x in self.link.guild_channels("123")],["1","3"])
        self.link.request.assert_called_once_with("/guilds/123/channels")

if __name__=="__main__": unittest.main()

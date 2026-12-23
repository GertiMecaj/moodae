import unittest
from unittest.mock import Mock
from poller import SnapshotTracker, DISCORD_EPOCH
from rules import MUDAE_ID
from discord_link import DiscordLink, APIError

NOW = 1_800_000_000_000

def mid(ms, suffix=0):
    return str(((ms-DISCORD_EPOCH)<<22) | suffix)

def message(ms, *, author=MUDAE_ID, heart=False, suffix=0):
    return {"id":mid(ms,suffix),"author":{"id":author},"content":"",
            "embeds":[{"title":"Example", "image":{"url":"https://example.invalid/pic.png"}}],
            "reactions":[{"emoji":{"name":"❤️"}}] if heart else []}

class SnapshotTests(unittest.TestCase):
    def test_ignore_non_mudae(self):
        t=SnapshotTracker(NOW)
        self.assertEqual(t.events([message(NOW+1000,author="111")],"1","2",NOW+2000),[])

    def test_ignore_historical(self):
        t=SnapshotTracker(NOW)
        self.assertEqual(t.events([message(NOW-1000)],"1","2",NOW+2000),[])

    def test_ignore_expired_roll_even_if_created_after_start(self):
        t=SnapshotTracker(NOW)
        self.assertEqual(t.events([message(NOW+1000)],"1","2",NOW+32000),[])

    def test_first_event_is_create_and_correct_scope(self):
        t=SnapshotTracker(NOW)
        events=t.events([message(NOW+1000)],"1","2",NOW+2000)
        self.assertEqual(len(events),1)
        self.assertEqual(events[0][0],"MESSAGE_CREATE")
        self.assertEqual(events[0][1]["guild_id"],"1")
        self.assertEqual(events[0][1]["channel_id"],"2")

    def test_delayed_heart_causes_update(self):
        t=SnapshotTracker(NOW)
        t.events([message(NOW+1000)],"1","2",NOW+2000)
        events=t.events([message(NOW+1000,heart=True)],"1","2",NOW+3000)
        self.assertEqual(events[0][0],"MESSAGE_UPDATE")
        self.assertEqual(events[0][1]["reactions"][0]["emoji"]["name"],"❤️")

    def test_identical_snapshot_not_reemitted(self):
        t=SnapshotTracker(NOW)
        m=message(NOW+1000,heart=True)
        t.events([m],"1","2",NOW+2000)
        self.assertEqual(t.events([m],"1","2",NOW+3000),[])

    def test_missing_reaction_clears_previous(self):
        t=SnapshotTracker(NOW)
        t.events([message(NOW+1000,heart=True)],"1","2",NOW+2000)
        m=message(NOW+1000); del m["reactions"]
        events=t.events([m],"1","2",NOW+3000)
        self.assertEqual(events[0][1]["reactions"],[])

class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.link=DiscordLink("offline-example")
        self.link.guild_channels=Mock(return_value=[{"id":"10"},{"id":"20"}])
        self.link.get_recent=Mock(return_value=[])
        self.event=Mock()
        self.status=Mock()

    def test_selected_channel_is_polled(self):
        self.link._stop.wait=Mock(return_value=True)
        self.link.start_poll("123","20",self.event,self.status)
        self.link.get_recent.assert_called_once_with("20")
        self.link._stop.wait.assert_called_once_with(1.0)
        self.assertFalse(self.link.is_ready())

    def test_channel_outside_server_not_polled(self):
        self.link.start_poll("123","30",self.event,self.status)
        self.link.get_recent.assert_not_called()

    def test_rate_limit_does_not_retry(self):
        self.link.get_recent.side_effect=APIError(429)
        self.link.start_poll("123",None,self.event,self.status)
        self.link.get_recent.assert_called_once_with("10")
        self.assertTrue(any("429" in call.args[0] for call in self.status.call_args_list))

    def test_auth_failure_does_not_retry(self):
        self.link.get_recent.side_effect=APIError(401)
        self.link.start_poll("123",None,self.event,self.status)
        self.link.get_recent.assert_called_once_with("10")
        self.assertFalse(self.link.is_ready())

    def test_all_channels_skips_forbidden(self):
        self.link.get_recent.side_effect=[APIError(403),[]]
        self.link._stop.wait=Mock(side_effect=[False,True])
        self.link.start_poll("123",None,self.event,self.status)
        self.assertEqual([call.args[0] for call in self.link.get_recent.call_args_list],["10","20"])
        self.assertEqual([call.args[0] for call in self.link._stop.wait.call_args_list],[2.0,2.0])

    def test_only_a_readable_channel_can_roll(self):
        self.link._polling=True
        self.link._ready.set()
        self.link._poll_readable.add("10")
        self.assertTrue(self.link.can_monitor("10"))
        self.assertFalse(self.link.can_monitor("20"))

    def test_rate_limited_send_clears_ready(self):
        self.link._polling=True
        self.link._ready.set()
        self.link._poll_readable.add("10")
        self.link.request=Mock(side_effect=APIError(429))
        with self.assertRaises(APIError):
            self.link.send_roll("10","$wa")
        self.assertFalse(self.link.is_ready())

    def test_rate_limited_reaction_clears_ready(self):
        self.link._polling=True
        self.link._ready.set()
        self.link._poll_readable.add("10")
        self.link.request=Mock(side_effect=APIError(429))
        with self.assertRaises(APIError):
            self.link.react("10","99","❤️")
        self.assertFalse(self.link.is_ready())

if __name__=="__main__": unittest.main()

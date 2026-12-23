import unittest
from collections import OrderedDict
from unittest.mock import Mock
from app import Watcher
from test_rules import roll
from rules import MUDAE_ID

class WatcherTests(unittest.TestCase):
    def setUp(self):
        self.w=Watcher.__new__(Watcher)
        self.w.running=True
        self.w.active_guild="100"
        self.w.cache=OrderedDict()
        self.w.seen=set()
        self.w.last_react=0
        self.w.threshold=Mock(); self.w.threshold.get.return_value="500"
        self.w.public_wishes=Mock(); self.w.public_wishes.get.return_value=True
        self.w.dry_run=Mock(); self.w.dry_run.get.return_value=True
        self.w.wishlist=Mock(); self.w.wishlist.get.return_value=""
        self.w.root=Mock()
        self.w.link=Mock()
        self.w.log=Mock()

    def message(self, mid="1", guild="100", channel="201", **args):
        return dict(roll(**args),id=mid,guild_id=guild,channel_id=channel)

    def test_test_mode_never_reacts(self):
        self.w.handle("MESSAGE_CREATE",self.message())
        self.w.log.assert_called_once()
        self.w.link.react.assert_not_called()

    def test_all_selected_server_channels(self):
        self.w.handle("MESSAGE_CREATE",self.message("1",channel="201"))
        self.w.handle("MESSAGE_CREATE",self.message("2",channel="202"))
        self.assertEqual(self.w.log.call_count,2)

    def test_other_server_ignored(self):
        self.w.handle("MESSAGE_CREATE",self.message(guild="999"))
        self.w.log.assert_not_called()
        self.assertEqual(len(self.w.cache),0)

    def test_non_mudae_ignored(self):
        self.w.handle("MESSAGE_CREATE",self.message(author="111"))
        self.w.log.assert_not_called()
        self.assertEqual(len(self.w.cache),0)

    def test_reaction_event_waits_for_mudae(self):
        m=self.message(emoji=None)
        self.w.handle("MESSAGE_CREATE",m)
        self.w.log.assert_not_called()
        self.w.handle("MESSAGE_REACTION_ADD",{"message_id":"1","user_id":"999","emoji":{"name":"❤️"}})
        self.w.log.assert_not_called()
        self.w.handle("MESSAGE_REACTION_ADD",{"message_id":"1","user_id":MUDAE_ID,"emoji":{"name":"❤️"}})
        self.w.log.assert_called_once()

    def test_duplicate_events_ignored(self):
        m=self.message()
        self.w.handle("MESSAGE_CREATE",m)
        self.w.handle("MESSAGE_UPDATE",{"id":"1","content":""})
        self.w.log.assert_called_once()

    def test_button_is_manual(self):
        self.w.handle("MESSAGE_CREATE",self.message(emoji=None,button=True))
        self.w.log.assert_called_once()
        self.w.link.react.assert_not_called()

if __name__=="__main__": unittest.main()

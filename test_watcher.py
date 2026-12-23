import unittest
from collections import OrderedDict
from unittest.mock import Mock
from app import Watcher
from test_rules import roll
from rules import MUDAE_ID
from message_kind import CommandContext

class WatcherTests(unittest.TestCase):
    def setUp(self):
        self.w=Watcher.__new__(Watcher)
        self.w.running=True
        self.w.active_guild="100"
        self.w.cache=OrderedDict()
        self.w.command_context=CommandContext()
        self.w.seen=set()
        self.w.claim_epoch=object()
        self.w.claim_executor=Mock()
        self.w.claim_executor.submit.return_value=True
        self.w.threshold=Mock(); self.w.threshold.get.return_value="500"
        self.w.public_wishes=Mock(); self.w.public_wishes.get.return_value=True
        self.w.dry_run=Mock(); self.w.dry_run.get.return_value=True
        self.w.wishlist=Mock(); self.w.wishlist.get.return_value=""
        self.w.root=Mock()
        self.w.link=Mock()
        self.w.log=Mock()
        self.w.record_character=Mock(return_value='1:0')
        self.w.set_character_result=Mock()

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

    def test_below_threshold_is_recorded_without_reaction(self):
        self.w.handle("MESSAGE_CREATE",self.message(value=35))
        self.w.record_character.assert_called_once()
        self.assertEqual(self.w.record_character.call_args.args[1].kakera,35)
        self.assertEqual(self.w.record_character.call_args.args[3],"Not matched")
        self.w.link.react.assert_not_called()

    def test_owned_character_is_recorded(self):
        self.w.handle("MESSAGE_CREATE",self.message(value=999,owned="Belongs to another player"))
        self.assertEqual(self.w.record_character.call_args.args[3],"Already owned")
        self.w.link.react.assert_not_called()

    def test_character_without_visible_value_is_recorded(self):
        m=self.message(emoji=None)
        m["embeds"][0]["description"]="Example series"
        self.w.handle("MESSAGE_CREATE",m)
        self.assertEqual(self.w.record_character.call_args.args[1].series,"Example series")
        self.assertIsNone(self.w.record_character.call_args.args[1].kakera)

    def test_multi_character_message_displays_all_and_does_not_claim(self):
        m=self.message(value=999)
        second=roll(888)["embeds"][0]
        second["author"]={"name":"Second Character"}
        m["embeds"].append(second)
        self.w.handle("MESSAGE_CREATE",m)
        self.assertEqual(self.w.record_character.call_count,2)
        self.assertEqual(self.w.record_character.call_args.args[1].name,"Second Character")
        self.w.link.react.assert_not_called()
        self.w.log.assert_not_called()

    def test_unrecognized_mudae_message_diagnostic(self):
        msg=self.message()
        msg["embeds"]=[]
        msg["content"]="No rolls left"
        self.w.handle("MESSAGE_CREATE",msg)
        self.w.log.assert_called_once()
        self.assertIn("No rolls left",self.w.log.call_args.args[2])
        self.w.record_character.assert_not_called()

    def test_record_upserts_instead_of_duplicating(self):
        w=Watcher.__new__(Watcher)
        w.character_records=OrderedDict()
        w.character_actions={}
        w.channels={"#mudae":{"id":"201","name":"mudae"}}
        w.character_tree=Mock()
        w.character_tree.exists.side_effect=[False,True]
        w.character_count=Mock()
        from rules import parse_characters
        m=self.message(value=99,emoji=None)
        c=parse_characters(m)[0]
        self.assertEqual(w.record_character("1",c,m,"Not matched"),"1:0")
        m["embeds"][0]["description"]="Example series\n**123** <:kakera:12345>"
        c=parse_characters(m)[0]
        self.assertEqual(w.record_character("1",c,m,"Not matched"),"1:0")
        self.assertEqual(len(w.character_records),1)
        w.character_tree.insert.assert_called_once()
        w.character_tree.item.assert_called_once()
        self.assertEqual(w.character_records["1:0"]["roll"].kakera,123)

    def test_consecutive_matching_rolls_are_submitted_without_fixed_cooldown(self):
        self.w.dry_run.get.return_value=False
        self.w.handle("MESSAGE_CREATE",self.message("1",value=501))
        self.w.handle("MESSAGE_CREATE",self.message("2",value=502))
        self.assertEqual(self.w.claim_executor.submit.call_count,2)
        self.w.link.react.assert_not_called()  # mock executor has not run them

    def test_immediate_worker_sends_once_and_reports_latency(self):
        import queue
        self.w.events=queue.Queue()
        self.w.dry_run.get.return_value=False
        self.w.link.can_monitor.return_value=True
        self.w.link.react.return_value=True
        self.w.handle("MESSAGE_CREATE",self.message("1",value=800))
        callback=self.w.claim_executor.submit.call_args.args[0]
        callback()
        self.w.link.react.assert_called_once_with("201","1","❤️")
        kind,data=self.w.events.get_nowait()
        self.assertEqual(kind,"action")
        self.assertIn("Reaction accepted in",data[-1])

    def test_mode_change_cancels_queued_claim(self):
        import queue
        self.w.events=queue.Queue()
        self.w.dry_run.get.return_value=False
        self.w.handle("MESSAGE_CREATE",self.message("1",value=800))
        callback=self.w.claim_executor.submit.call_args.args[0]
        self.w.claim_epoch=object()
        callback()
        self.w.link.react.assert_not_called()

    def test_verified_lookup_not_reported_as_waiting_or_claimed(self):
        m=self.message(value=999,emoji=None)
        m["_moodae_kind"]="lookup"
        self.w.handle("MESSAGE_CREATE",m)
        self.assertEqual(self.w.record_character.call_args.args[3],"Lookup — not a roll")
        self.w.claim_executor.submit.assert_not_called()
        self.w.root.bell.assert_not_called()

    def test_lookup_reaction_never_causes_claim(self):
        self.w.dry_run.get.return_value=False
        m=self.message(value=999,emoji="❤️")
        m["_moodae_kind"]="lookup"
        self.w.handle("MESSAGE_CREATE",m)
        self.w.claim_executor.submit.assert_not_called()
        self.w.root.bell.assert_not_called()

    def test_unverified_info_is_not_waiting_for_heart(self):
        m=self.message(value=999,emoji=None)
        self.w.handle("MESSAGE_CREATE",m)
        self.assertEqual(self.w.record_character.call_args.args[3],"Unverified character info; no claim control")
        self.w.root.bell.assert_not_called()

    def test_confirmed_roll_without_heart_status(self):
        m=self.message(value=999,emoji=None)
        m["_moodae_kind"]="roll"
        self.w.handle("MESSAGE_CREATE",m)
        self.assertEqual(self.w.record_character.call_args.args[3],"Matched — add heart immediately")
        self.w.root.bell.assert_called_once()
        self.w.link.react.assert_not_called()  # Test mode

    def test_confirmed_roll_immediately_adds_standard_heart(self):
        import queue
        self.w.events=queue.Queue()
        self.w.dry_run.get.return_value=False
        self.w.link.can_monitor.return_value=True
        self.w.link.react.return_value=True
        m=self.message(value=999,emoji=None)
        m["_moodae_kind"]="roll"
        self.w.handle("MESSAGE_CREATE",m)
        callback=self.w.claim_executor.submit.call_args.args[0]
        callback()
        self.w.link.react.assert_called_once_with("201","1","💖")
        self.w.handle("MESSAGE_REACTION_ADD",{"message_id":"1","user_id":MUDAE_ID,"emoji":{"name":"❤️"}})
        self.w.claim_executor.submit.assert_called_once()

    def test_queued_roll_already_owned_is_not_reacted(self):
        import queue
        self.w.events=queue.Queue()
        self.w.dry_run.get.return_value=False
        self.w.link.can_monitor.return_value=True
        m=self.message(value=999,emoji=None)
        m["_moodae_kind"]="roll"
        self.w.handle("MESSAGE_CREATE",m)
        callback=self.w.claim_executor.submit.call_args.args[0]
        self.w.cache["1"]["embeds"][0]["footer"]={"text":"Belongs to Another Player"}
        callback()
        self.w.link.react.assert_not_called()

if __name__=="__main__": unittest.main()

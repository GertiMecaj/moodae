import unittest
from message_kind import command_kind, CommandContext, classify_character, claimable_character, claim_reaction
from rules import parse_roll
from poller import SnapshotTracker, DISCORD_EPOCH
from test_rules import roll

NOW=1800000000000
def snow(ms,seq=0):
    return str(((ms-DISCORD_EPOCH)<<22)|seq)
def command(ms,text):
    return {"id":snow(ms),"author":{"id":"321"},"content":text}
def bot(ms,emoji=None,**extras):
    return dict(roll(777,emoji=emoji),id=snow(ms),**extras)

class ClassificationTests(unittest.TestCase):
    def test_command_kinds(self):
        self.assertEqual(command_kind("$im Example Character"),"lookup")
        self.assertEqual(command_kind("$infomarry Example"),"lookup")
        self.assertEqual(command_kind("$wa"),"roll")
        self.assertIsNone(command_kind("$wa anything"))
        self.assertIsNone(command_kind("ordinary message"))

    def test_info_not_eligible_even_with_reaction(self):
        m=bot(NOW,emoji="❤️",_moodae_kind="lookup")
        c=parse_roll(m)
        self.assertEqual(classify_character(m,c),"Lookup")
        self.assertFalse(claimable_character(m,c))

    def test_unknown_no_heart_never_eligible(self):
        m=bot(NOW)
        c=parse_roll(m)
        self.assertEqual(classify_character(m,c),"Unverified")
        self.assertFalse(claimable_character(m,c))

    def test_visible_heart_roll(self):
        m=bot(NOW,emoji="❤️")
        c=parse_roll(m)
        self.assertEqual(classify_character(m,c),"Roll")
        self.assertTrue(claimable_character(m,c))

    def test_confirmed_roll_without_heart_has_standard_reaction(self):
        m=bot(NOW,_moodae_kind="roll")
        c=parse_roll(m)
        self.assertEqual(classify_character(m,c),"Roll")
        self.assertTrue(claimable_character(m,c))
        self.assertEqual(claim_reaction(m,c),"💖")

    def test_confirmed_button_roll_not_reacted(self):
        m=dict(roll(777,emoji=None,button=True),_moodae_kind="roll")
        self.assertIsNone(claim_reaction(m,parse_roll(m)))

    def test_referenced_lookup(self):
        ctx=CommandContext()
        m=bot(NOW,referenced_message=command(NOW-1000,"$im Example"))
        self.assertEqual(ctx.evidence(m,"2")[0],"lookup")

    def test_named_slash_interaction(self):
        ctx=CommandContext()
        m=bot(NOW,interaction={"name":"wa"})
        self.assertEqual(ctx.evidence(m,"2")[0],"roll")

    def test_ambiguous_neighbor_commands(self):
        ctx=CommandContext()
        ctx.remember(command(NOW+500,"$im Example"),"2")
        ctx.remember(command(NOW+1000,"$wa"),"2")
        self.assertIsNone(ctx.evidence(bot(NOW+2000),"2")[0])

    def test_other_channel_command_ignored(self):
        ctx=CommandContext()
        ctx.remember(command(NOW+1000,"$im Example"),"3")
        self.assertIsNone(ctx.evidence(bot(NOW+2000),"2")[0])

    def test_polling_context_retained_without_logging_user_messages(self):
        t=SnapshotTracker(NOW)
        m=bot(NOW+1500)
        cmd=command(NOW+1000,"$im Example")
        events=t.events([m,cmd],"1","2",NOW+2000)
        self.assertEqual(len(events),1)
        self.assertEqual(events[0][1]["_moodae_kind"],"lookup")
        self.assertNotIn("$im Example",str(events[0][1]))
        m["reactions"]=[{"emoji":{"name":"❤️"}}]
        # command no longer appears in later recent-message snapshots
        events=t.events([m],"1","2",NOW+3000)
        self.assertEqual(events[0][0],"MESSAGE_UPDATE")
        self.assertEqual(events[0][1]["_moodae_kind"],"lookup")
        c=parse_roll(events[0][1])
        self.assertFalse(claimable_character(events[0][1],c))

if __name__=="__main__": unittest.main()

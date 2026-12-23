import unittest
from rules import *

def roll(value=501, wish="", owned="", emoji="❤️", author=MUDAE_ID, button=False):
    return {"author":{"id":author},"content":wish,"embeds":[{"author":{"name":"Example Character"},
      "description":f"Example series\n**{value:,}** <:kakera:12345>\n{owned}",
      "image":{"url":"https://example.invalid/example.png"}}],
      "reactions":[{"emoji":{"name":emoji,"id":None}}] if emoji else [],
      "components":[{"components":[{"type":2,"emoji":{"name":"❤️"},"label":""}]}] if button else []}

class RollTests(unittest.TestCase):
    def test_over_threshold(self):
        self.assertEqual(parse_roll(roll(501)).kakera,501)
        self.assertEqual(match_reason(parse_roll(roll(501)),500,set()),"501 kakera > 500")
    def test_exact_threshold(self):
        self.assertIsNone(match_reason(parse_roll(roll(500)),500,set()))
    def test_thousands(self):
        self.assertEqual(parse_roll(roll(1234)).kakera,1234)
    def test_public_wish(self):
        self.assertEqual(match_reason(parse_roll(roll(3,"Wished by <@123>")),500,set()),"public wish")
    def test_local_wish(self):
        self.assertEqual(match_reason(parse_roll(roll(4)),500,{"example character"}),"local wishlist")
    def test_owned(self):
        self.assertIsNone(match_reason(parse_roll(roll(999,owned="Belongs to another player")),500,set()))
    def test_non_mudae(self):
        self.assertIsNone(parse_roll(roll(author="123")))
    def test_button(self):
        r=parse_roll(roll(999,emoji=None,button=True))
        self.assertTrue(r.button); self.assertIsNone(r.emoji)
    def test_missing_reaction(self):
        self.assertIsNone(parse_roll(roll(999,emoji=None)).emoji)
    def test_public_wish_disabled(self):
        self.assertIsNone(match_reason(parse_roll(roll(3,"Wished by <@123>")),500,set(),False))
    def test_unrelated_numbers(self):
        m=roll(); m["embeds"][0]["description"]="Claims: #501\nLikes: #900"
        self.assertIsNone(parse_roll(m).kakera)
    def test_no_embed(self):
        self.assertIsNone(parse_roll({"author":{"id":MUDAE_ID},"content":"Wished by <@123>"}))

if __name__=="__main__": unittest.main()

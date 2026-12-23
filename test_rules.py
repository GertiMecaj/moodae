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

class CharacterInfoTests(unittest.TestCase):
    def test_series_ranks_owner_wish_and_kakera(self):
        msg=roll(1234,"**Wished by:** <@123>",owned="Belongs to <@456>")
        msg["mentions"]=[{"id":"123","username":"friend"},{"id":"456","global_name":"Owner"}]
        msg["embeds"][0]["description"]="86 Eighty-Six\nClaims: #2,345\nLikes: #678\n<:kakera:12345> **1,234**"
        msg["embeds"][0]["footer"]={"text":"Belongs to <@456>"}
        c=parse_characters(msg)[0]
        self.assertEqual(c.series,"86 Eighty-Six")
        self.assertEqual(c.kakera,1234)
        self.assertEqual(c.claims_rank,2345)
        self.assertEqual(c.likes_rank,678)
        self.assertIn("@friend", c.wished_by)
        self.assertEqual(c.owner,"@Owner")
        self.assertTrue(c.owned)
        self.assertIsNone(match_reason(c,500,set()))

    def test_character_without_value_or_claim_control(self):
        msg=roll(123,emoji=None)
        msg["embeds"][0]["description"]="Example series"
        c=parse_characters(msg)[0]
        self.assertEqual(c.name,"Example Character")
        self.assertEqual(c.series,"Example series")
        self.assertIsNone(c.kakera)
        self.assertIsNone(c.emoji)

    def test_image_less_ranked_character(self):
        msg=roll(123,emoji=None)
        del msg["embeds"][0]["image"]
        msg["embeds"][0]["description"]="Example series\nClaims: #100\nKakera: 123"
        c=parse_characters(msg)[0]
        self.assertEqual(c.claims_rank,100)
        self.assertEqual(c.kakera,123)

    def test_fields_series_and_kakera(self):
        msg=roll(600)
        msg["embeds"][0]["description"]=""
        msg["embeds"][0]["fields"]=[{"name":"Series","value":"Example Game"},{"name":"Kakera","value":"600"}]
        c=parse_characters(msg)[0]
        self.assertEqual(c.series,"Example Game")
        self.assertEqual(c.kakera,600)

    def test_non_character_heading_excluded(self):
        msg=roll(500)
        msg["embeds"][0]["author"]={"name":"Your harem"}
        self.assertEqual(parse_characters(msg),[])

    def test_two_characters_independent_values(self):
        msg=roll(600)
        second=roll(99)["embeds"][0]
        second["author"]={"name":"Other Name"}
        msg["embeds"].append(second)
        c=parse_characters(msg)
        self.assertEqual([(r.name,r.kakera,r.embed_index) for r in c],[("Example Character",600,0),("Other Name",99,1)])

if __name__=="__main__": unittest.main()

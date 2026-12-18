"""Tests for shop card-name verification against reference descriptions."""

import unittest

from src.cardgame import name_check


class CardNameCheckTests(unittest.TestCase):
    KNOWN = {"双射之冠", "双子之冠", "孪生之冠", "二进之冠"}

    def test_exact_name_and_description_is_accepted(self):
        got, why = name_check.shop_name(
            "二进之冠", "若打出的传闻只有2张参与计分 +15可信度 宿命：当前可信度+0", self.KNOWN)
        self.assertEqual(got, "二进之冠")
        self.assertIn("desc 二进之冠", why)

    def test_description_corrects_a_legal_but_wrong_name(self):
        got, why = name_check.shop_name(
            "双射之冠", "打出的传闻包含成对类型+8可信度", self.KNOWN)
        self.assertEqual(got, "双子之冠")
        self.assertIn("双射之冠->双子之冠", why)

    def test_ocr_alias_is_normalised_before_matching(self):
        got, why = name_check.shop_name(
            "李生之冠", name_check.REF["孪生之冠"], self.KNOWN)
        self.assertEqual(got, "孪生之冠")
        self.assertIn("desc 孪生之冠", why)

    def test_unrelated_title_is_never_bought_from_description_alone(self):
        got, why = name_check.shop_name(
            "保温杯", name_check.REF["双射之冠"], self.KNOWN)
        self.assertIsNone(got)
        self.assertIn("unknown", why)
        self.assertIsNone(name_check.shop_name("", name_check.REF["双射之冠"], self.KNOWN)[0])

    def test_description_cannot_name_a_card_outside_similar_candidates(self):
        got, why = name_check.shop_name(
            "双子之冠", name_check.REF["双子之冠"], {"双射之冠"})
        self.assertIsNone(got)
        self.assertIn("unconfirmed", why)

    def test_missing_or_short_description_is_not_guessed(self):
        got, why = name_check.shop_name("双射之冠", "打出的传闻", self.KNOWN)
        self.assertIsNone(got)
        self.assertIn("unconfirmed", why)

    def test_known_name_without_a_confusable_neighbour_needs_no_description(self):
        got, why = name_check.shop_name("二进之冠", "", {"二进之冠"})
        self.assertEqual(got, "二进之冠")
        self.assertIn("nothing similar", why)

    def test_core_strips_spaces_and_edition_suffix(self):
        self.assertEqual(name_check.core(" 加冕 宿命：计分时 +\u200b"), "加冕")
        self.assertEqual(name_check.core("ＡＢＣ　１２３"), "ABC123")
        self.assertIsNone(name_check.score("未知卡", "任何描述"))
        self.assertIn("孪生之冠", name_check.similar("李生之冠", self.KNOWN))
        self.assertIn("孪生之冠", name_check.similar("孪之冠", self.KNOWN))


if __name__ == "__main__":
    unittest.main()

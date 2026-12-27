import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from spelling import get_checker, issues_for_text


class SpellingTests(unittest.TestCase):
    def test_unknown_word_gets_a_typing_safe_suggestion(self):
        checker = get_checker()
        self.assertNotIn("màuu", checker.lexicon)
        self.assertIn("màu", checker.suggest("màuu"))
        issue = next(item for item in issues_for_text("màuu", "headword") if item["kind"] == "unknown_word")
        self.assertEqual(issue["token"], "màuu")
        self.assertFalse(issue["auto"])
        self.assertEqual(issue["start"], 0)
        self.assertEqual(issue["end"], 4)

    def test_mechanical_issues_are_reviewable_and_marked_auto(self):
        issues = {item["kind"]: item for item in issues_for_text("d.  Nội dung , sai,đúng.", "body")}
        self.assertTrue(issues["double_space"]["auto"])
        self.assertEqual(issues["double_space"]["replacement"], " ")
        self.assertTrue(issues["space_before_punctuation"]["auto"])
        self.assertTrue(issues["missing_space_after_punctuation"]["auto"])
        self.assertEqual(issues["missing_space_after_punctuation"]["token"], ",")


if __name__ == "__main__":
    unittest.main()

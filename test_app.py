import unittest
import app

class TestApp(unittest.TestCase):
    def setUp(self):
        self.original_save = app.save_state
        app.save_state = lambda s: None

    def tearDown(self):
        app.save_state = self.original_save

    def test_rollover_same_date(self):
        state = {"date":"2026-12-25","tasks":[{"id":1,"title":"A","done":True,"custom":False},{"id":7,"title":"C","done":True,"custom":True}],"history":[]}
        today_str = "2026-12-25"
        result = app.rollover(state, today_str)
        self.assertEqual(result["date"], "2026-12-25")
        self.assertEqual(result["history"], [])

    def test_rollover_new_date_all_done_non_custom(self):
        state = {"date":"2026-12-25","tasks":[{"id":1,"title":"A","done":True,"custom":False},{"id":7,"title":"C","done":True,"custom":True}],"history":[]}
        today_str = "2026-12-26"
        result = app.rollover(state, today_str)
        self.assertEqual(result["date"], "2026-12-26")
        self.assertIn("2026-12-25", result["history"])
        for t in result["tasks"]:
            self.assertFalse(t["done"])

    def test_rollover_new_date_with_custom(self):
        state = {"date":"2026-12-25","tasks":[{"id":1,"title":"A","done":True,"custom":False},{"id":7,"title":"C","done":True,"custom":True}],"history":[]}
        today_str = "2026-12-26"
        result = app.rollover(state, today_str)
        self.assertEqual(result["date"], "2026-12-26")
        self.assertIn("2026-12-25", result["history"])
        custom_tasks = [t for t in result["tasks"] if t.get("custom")]
        self.assertFalse(any(t["done"] for t in custom_tasks))

    def test_streak_consecutive(self):
        history = ["2026-12-20", "2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24"]
        today_str = "2026-12-25"
        self.assertEqual(app.streak(history, today_str), 5)

    def test_streak_break(self):
        history = ["2026-12-20", "2026-12-21", "2026-12-23"]
        today_str = "2026-12-25"
        self.assertEqual(app.streak(history, today_str), 0)

    def test_streak_yesterday_only(self):
        history = ["2026-12-24"]
        today_str = "2026-12-25"
        self.assertEqual(app.streak(history, today_str), 1)

    def test_progress_empty(self):
        self.assertEqual(app.progress([]), 0)

    def test_progress_full(self):
        tasks = [{"id":1,"title":"A","done":True},{"id":2,"title":"B","done":True}]
        self.assertEqual(app.progress(tasks), 100)

    def test_progress_partial(self):
        tasks = [{"id":1,"title":"A","done":True},{"id":2,"title":"B","done":False}]
        self.assertEqual(app.progress(tasks), 50)

    def test_nudge_hour_8_pct_50(self):
        result = app.nudge(8, 50)
        self.assertIn("garapan", result.lower())

    def test_nudge_hour_14_pct_50(self):
        result = app.nudge(14, 50)
        self.assertIn("garapan", result.lower())

    def test_nudge_hour_20_pct_50(self):
        result = app.nudge(20, 50)
        self.assertIn("garapan", result.lower())

    def test_nudge_hour_23_pct_50(self):
        result = app.nudge(23, 50)
        self.assertIn("garapan", result.lower())

    def test_nudge_pct_100_vs_0(self):
        r100 = app.nudge(14, 100)
        r0 = app.nudge(14, 0)
        self.assertNotEqual(r100, r0)

    def test_checklist_markdown_done(self):
        state = {"date":"2026-12-25","tasks":[{"id":1,"title":"A","done":True},{"id":2,"title":"B","done":False}],"history":[]}
        md = app.checklist_markdown(state)
        self.assertIn("- [x] A", md)
        self.assertIn("- [ ] B", md)

    def test_validate_title_empty(self):
        result = app.validate_title("")
        self.assertFalse(result[0])

    def test_validate_title_over_80(self):
        long_title = "A" * 81
        result = app.validate_title(long_title)
        self.assertFalse(result[0])

    def test_validate_title_non_string(self):
        result = app.validate_title(123)
        self.assertFalse(result[0])

if __name__ == "__main__":
    unittest.main()
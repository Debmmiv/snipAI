import unittest

import _bootstrap  # noqa: F401

from snipai.state import SnipState


class SelectionTests(unittest.TestCase):
    def test_double_trigger_is_ignored(self):
        s = SnipState()
        self.assertTrue(s.begin_selection())
        self.assertFalse(s.begin_selection())

    def test_cancel_resets_so_hotkey_works_again(self):
        # Regression: Esc used to leave the app stuck in "snipping" forever.
        s = SnipState()
        s.begin_selection()
        s.end_selection()  # what the cancel path calls
        self.assertTrue(s.begin_selection())

    def test_completed_selection_resets(self):
        s = SnipState()
        s.begin_selection()
        s.end_selection()
        self.assertFalse(s.selecting)

    def test_failed_start_resets(self):
        s = SnipState()
        s.begin_selection()
        s.end_selection()  # e.g. screen grab raised
        self.assertTrue(s.begin_selection())


class RequestTests(unittest.TestCase):
    def test_new_request_supersedes_old(self):
        s = SnipState()
        a = s.new_request()
        b = s.new_request()
        self.assertTrue(a.cancel.is_set())
        self.assertFalse(b.cancel.is_set())
        self.assertFalse(s.is_current(a.id))
        self.assertTrue(s.is_current(b.id))

    def test_stale_result_is_dropped(self):
        s = SnipState()
        a = s.new_request()
        b = s.new_request()
        self.assertFalse(s.finish(a.id))  # late answer to the old snip
        self.assertTrue(s.finish(b.id))
        self.assertFalse(s.busy)

    def test_cancel_request(self):
        s = SnipState()
        a = s.new_request()
        s.cancel_request()
        self.assertTrue(a.cancel.is_set())
        self.assertFalse(s.busy)
        self.assertFalse(s.finish(a.id))

    def test_finish_twice(self):
        s = SnipState()
        a = s.new_request()
        self.assertTrue(s.finish(a.id))
        self.assertFalse(s.finish(a.id))

    def test_shutdown_cancels_everything(self):
        s = SnipState()
        s.begin_selection()
        a = s.new_request()
        s.shutdown()
        self.assertTrue(a.cancel.is_set())
        self.assertFalse(s.selecting)
        self.assertFalse(s.busy)


if __name__ == "__main__":
    unittest.main()

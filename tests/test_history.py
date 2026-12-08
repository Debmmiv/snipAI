import tempfile
import time
import unittest
from pathlib import Path

import _bootstrap  # noqa: F401

from snipai.history import HistoryStore


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = HistoryStore(Path(self.tmp.name) / "sub" / "h.db")

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_and_list_newest_first(self):
        a = self.store.add("summarize", "first", created_at=100)
        b = self.store.add("tldr", "second", created_at=200)
        entries = self.store.list()
        self.assertEqual([e.id for e in entries], [b, a])
        self.assertEqual(entries[0].mode, "tldr")
        self.assertIsNone(entries[0].source_text)

    def test_source_text_only_when_given(self):
        i = self.store.add("summarize", "s", source_text="the text")
        self.assertEqual(self.store.get(i).source_text, "the text")

    def test_delete_and_clear(self):
        a = self.store.add("m", "a")
        self.store.add("m", "b")
        self.store.delete(a)
        self.assertEqual(self.store.count(), 1)
        self.store.clear()
        self.assertEqual(self.store.count(), 0)
        self.assertIsNone(self.store.get(a))

    def test_prune_by_count(self):
        for i in range(10):
            self.store.add("m", f"s{i}", created_at=1000 + i)
        removed = self.store.prune(max_entries=3, max_days=3650, now=2000)
        self.assertEqual(removed, 7)
        self.assertEqual([e.summary for e in self.store.list()], ["s9", "s8", "s7"])

    def test_prune_by_age(self):
        now = time.time()
        self.store.add("m", "old", created_at=now - 40 * 86400)
        self.store.add("m", "new", created_at=now - 1 * 86400)
        removed = self.store.prune(max_entries=100, max_days=30, now=now)
        self.assertEqual(removed, 1)
        self.assertEqual([e.summary for e in self.store.list()], ["new"])

    def test_limit(self):
        for i in range(5):
            self.store.add("m", str(i), created_at=i)
        self.assertEqual(len(self.store.list(limit=2)), 2)

    def test_persists_between_instances(self):
        self.store.add("m", "kept")
        again = HistoryStore(self.store.path)
        self.assertEqual(again.list()[0].summary, "kept")


if __name__ == "__main__":
    unittest.main()

import tempfile
import unittest
from pathlib import Path

from pipeline import validate
from pipeline.db import DB


class Cast(unittest.TestCase):
    names = list("abcdefghijk")

    def test_new_faces_first(self):
        for _ in range(30):
            c = validate.cast(self.names, [{"a", "b"}, {"c"}, {"d", "e"}])
            self.assertEqual(len(set(c)), 4)
            self.assertFalse(set(c) & set("abcde"))

    def test_oldest_return_first_when_all_were_used(self):
        self.assertEqual(set(validate.cast(list("abcdef"), [{"a", "b"}, {"c", "d", "e", "f"}])), set("cdef"))

    def test_casts_from_register(self):
        with tempfile.TemporaryDirectory() as d:
            db = DB(Path(d) / "x.sqlite")
            db.put("1", topic="t", status="published", board={"scenes": [{"actors": [{"character": "maya"}, {}]}, {}]})
            db.put("2", topic="u", status="failed", board={"scenes": [{"actors": [{"character": "leo"}]}]})
            self.assertEqual(db.recent_casts(), [{"maya", "adam"}])

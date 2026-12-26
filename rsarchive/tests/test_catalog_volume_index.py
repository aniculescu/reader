from __future__ import annotations

import sqlite3
import unittest

from rsarchive.catalog import db, volume_index


class TestVolumeIndex(unittest.TestCase):
    def setUp(self):
        self.conn = db.init_db(":memory:", seed=True)
        self.conn.execute("INSERT INTO volumes(ga,title_en) VALUES ('20','The Riddle of Man')")
        self.conn.execute("INSERT INTO volumes(ga,title_en) VALUES ('228','Initiation')")
        self.conn.commit()

    def tearDown(self):
        self.conn.close()

    def test_one_document_can_reference_multiple_volumes_without_text(self):
        digest = "a" * 64
        for ga in ("20", "228"):
            self.assertTrue(volume_index.attach_document(
                self.conn, ga, "Reading", "combined.docx", "docx", "selection", digest))
            self.assertFalse(volume_index.attach_document(
                self.conn, ga, "Reading", "combined.docx", "docx", "selection", digest))
        self.assertEqual(2, self.conn.execute("SELECT count(*) FROM volume_documents").fetchone()[0])
        self.assertEqual(0, self.conn.execute("SELECT count(*) FROM lectures").fetchone()[0])
        with self.assertRaises(ValueError):
            volume_index.attach_document(
                self.conn, "20", "Reading", "combined.docx", "docx", "selection", "b" * 64)

    def test_volume_subject_is_proposed_and_preserved(self):
        self.conn.execute("INSERT INTO subjects(name,slug) VALUES ('Consciousness Soul','consciousness-soul')")
        args = dict(approach_note="Historical account", evidence="Contents: current epoch")
        self.assertTrue(volume_index.tag_volume(self.conn, "20", "consciousness-soul", **args))
        self.assertFalse(volume_index.tag_volume(self.conn, "20", "consciousness-soul", **args))
        row = self.conn.execute("SELECT status, approach_note FROM volume_subjects WHERE ga='20'").fetchone()
        self.assertEqual(("proposed", "Historical account"), tuple(row))
        with self.assertRaises(ValueError):
            volume_index.tag_volume(
                self.conn, "20", "consciousness-soul",
                approach_note="Different", evidence="Contents: current epoch")


if __name__ == "__main__":
    unittest.main()

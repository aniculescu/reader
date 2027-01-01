from __future__ import annotations

import unittest

from rsarchive.catalog import db, review_queue, volume_index


class ReviewQueueTest(unittest.TestCase):
    def setUp(self):
        self.conn = db.init_db(":memory:", seed=True)
        self.addCleanup(self.conn.close)
        self.conn.execute("INSERT INTO volumes(ga,title_en) VALUES ('57','Where to Find')")
        self.conn.execute("INSERT INTO lectures(id,ga,url,title_en) VALUES (1,'57','u1','One')")
        self.conn.execute("INSERT INTO refs(id,from_lecture_id,kind,cue_text,target_hint,status) "
                          "VALUES (5,1,'implicit','some time ago','time ago','proposed')")
        volume_index.attach_document(self.conn, "57", "exports", "a: b.docx", "docx",
                                     "complete", "a" * 64)
        self.conn.commit()

    def test_counts_and_filters(self):
        self.assertEqual(review_queue.counts(self.conn),
                         {"refs": 1, "tags": 0, "documents": 1, "volume_subjects": 0})
        self.assertEqual(review_queue.queue(self.conn, "refs", ga="057")["total"], 1)
        self.assertEqual(review_queue.queue(self.conn, "refs", ga="5")["total"], 0)
        self.assertEqual(review_queue.queue(self.conn, "documents", query="B.DOCX")["total"], 1)

    def test_a_document_is_approved_and_can_be_undone(self):
        key = review_queue.queue(self.conn, "documents")["items"][0]["key"]
        review_queue.decide(self.conn, "documents", key, "approved")
        self.assertEqual(review_queue.counts(self.conn)["documents"], 0)
        review_queue.decide(self.conn, "documents", key, "proposed")
        self.assertEqual(review_queue.counts(self.conn)["documents"], 1)

    def test_an_unresolved_reference_needs_a_target(self):
        [item] = review_queue.queue(self.conn, "refs")["items"]
        self.assertTrue(item["needs_target"])
        with self.assertRaises(ValueError):
            review_queue.decide(self.conn, "refs", "5", "approved")
        review_queue.set_target(self.conn, "5", ga="57")
        [done] = review_queue.queue(self.conn, "refs", "approved")["items"]
        self.assertEqual(done["target"], "Where to Find (GA 57)")

    def test_all_statuses_and_a_volume_overview(self):
        self.conn.execute("INSERT INTO subjects(id,name,slug) VALUES (900,'Warmth','warmth')")
        self.conn.execute("INSERT INTO lecture_subjects(lecture_id,subject_id,status) "
                          "VALUES (1,900,'approved')")
        volume_index.tag_volume(self.conn, "57", "warmth", approach_note="n", evidence="e")
        self.assertEqual([i["status"] for i in review_queue.queue(self.conn, "tags", "all")["items"]],
                         ["approved"])
        view = review_queue.volume_overview(self.conn, "57")
        self.assertEqual([(s["name"], s["status"]) for s in view["subjects"]],
                         [("Warmth", "proposed")])
        self.assertEqual(view["themes"][0]["lectures"][0]["status"], "approved")
        with self.assertRaises(KeyError):
            review_queue.volume_overview(self.conn, "999")

    def test_volumes_are_grouped_and_typed_by_ga_number(self):
        self.assertEqual([review_queue.category(g) for g in ("9", "28", "29", "46", "51", "90a", "48")],
                         ["books", "books", "articles", "articles", "lectures", "lectures", "other"])
        self.conn.execute("INSERT INTO subjects(id,name,slug) VALUES (900,'Warmth','warmth')")
        self.conn.execute("INSERT INTO lecture_subjects(lecture_id,subject_id,status) "
                          "VALUES (1,900,'proposed')")
        [volume] = review_queue.by_volume(self.conn, kind_of="lectures")["volumes"]
        self.assertEqual((volume["ga"], volume["themes"][0]["name"]), ("57", "Warmth"))
        review_queue.decide(self.conn, "tags", volume["themes"][0]["lectures"][0]["key"], "approved")
        self.assertEqual(review_queue.by_volume(self.conn)["total"], 0)
        self.assertEqual(review_queue.by_volume(self.conn, "all", kind_of="books")["total"], 0)

    def test_subjects_and_themes_are_added_by_hand_as_approved(self):
        review_queue.add(self.conn, "057", "Warmth  Ether", note="n")
        review_queue.add(self.conn, "57", "warmth ether", lecture_ids=[1])
        view = review_queue.volume_overview(self.conn, "57")
        self.assertEqual([(s["name"], s["status"], s["note"]) for s in view["subjects"]],
                         [("Warmth Ether", "approved", "n")])
        self.assertEqual([(t["name"], t["lectures"][0]["status"]) for t in view["themes"]],
                         [("Warmth Ether", "approved")])
        for bad in ({"lecture_ids": []}, {"lecture_ids": [99]}):
            with self.assertRaises(ValueError):
                review_queue.add(self.conn, "57", "Light", **bad)
        with self.assertRaises(KeyError):
            review_queue.add(self.conn, "999", "Light")

    def test_a_book_subject_names_its_chapter_and_takes_no_lecture_themes(self):
        self.assertEqual(
            [review_queue.book_scope(e) for e in (
                "Theosophy, Chapter 1: The Essential Nature of Man", "The Riddle of Man; German Idealism",
                "", "Theosophy", "Chapter: Sleep and Death")],
            ["Chapter 1: The Essential Nature of Man", "Part: German Idealism",
             "Whole book", "Whole book", "Chapter: Sleep and Death"])
        self.conn.execute("INSERT INTO volumes(ga,title_en) VALUES ('9','Theosophy')")
        review_queue.add(self.conn, "9", "Sleep", chapter="Three Worlds")
        [subject] = review_queue.volume_overview(self.conn, "9")["subjects"]
        self.assertEqual(subject["scope"], "Chapter: Three Worlds")
        with self.assertRaises(ValueError):
            review_queue.add(self.conn, "9", "Sleep", lecture_ids=[1])

    def test_bad_input_is_refused(self):
        with self.assertRaises(ValueError):
            review_queue.queue(self.conn, "lectures")
        with self.assertRaises(KeyError):
            review_queue.decide(self.conn, "volume_subjects", "57:999", "approved")


if __name__ == "__main__":
    unittest.main()

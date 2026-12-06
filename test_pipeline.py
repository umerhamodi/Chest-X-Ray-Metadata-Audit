import csv
import sqlite3
import tempfile
import unittest
from pathlib import Path

from pipeline import load, report, split_for

class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.db = Path(self.directory.name) / "test.sqlite"
        self.source = Path(__file__).with_name("sample.csv")

    def test_repeat_does_not_duplicate_records(self):
        first = load(self.source, self.db)
        snapshot = report(self.db)
        second = load(self.source, self.db)
        self.assertEqual(first["inserted"], 7)
        self.assertEqual(second["unchanged"], 7)
        self.assertEqual(second["rejected"], 2)
        self.assertEqual(snapshot, report(self.db))
        self.assertEqual(snapshot["counts"], dict(patients=6, images=7, image_labels=8, quarantine=2))
        self.assertEqual(snapshot["orphan_rows"], 0)

    def test_patient_split_and_conflicting_id(self):
        load(self.source, self.db)
        with sqlite3.connect(self.db) as db:
            rows = db.execute("""SELECT i.image_id,p.patient_id,p.split
                                 FROM images i JOIN patients p USING(patient_id)
                                 WHERE i.image_id IN ('demo01.png','demo02.png','demo07.png')
                                 ORDER BY i.image_id""").fetchall()
            self.assertEqual(rows, [
                ("demo01.png", 1, split_for(1)), ("demo02.png", 1, split_for(1)),
                ("demo07.png", 10, split_for(10))
            ])
            self.assertEqual(db.execute("SELECT count(*) FROM patients WHERE patient_id=99").fetchone()[0], 0)

    def test_incremental_label_correction(self):
        load(self.source, self.db)
        correction = self.db.with_suffix(".csv")
        with correction.open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(("Image Index", "Patient ID", "Finding Labels"))
            writer.writerow(("demo01.png", "1", "Mass|Mass"))
            writer.writerow(("demo08.png", "11", "Effusion"))
        stats = load(correction, self.db)
        self.assertEqual((stats["updated"], stats["inserted"]), (1, 1))
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT label FROM image_labels WHERE image_id='demo01.png'").fetchall(), [("Mass",)])

    def test_missing_header_rejected(self):
        invalid = self.db.with_suffix(".csv")
        invalid.write_text("patient_id,other\n1,test\n")
        with self.assertRaisesRegex(ValueError, "Expected columns"):
            load(invalid, self.db)
        self.assertFalse(self.db.exists())

if __name__ == "__main__":
    unittest.main()


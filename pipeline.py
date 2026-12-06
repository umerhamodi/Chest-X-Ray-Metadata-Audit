"""Load NIH-compatible chest X-ray metadata into a local SQLite warehouse."""
import argparse
import csv
import hashlib
import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS patients (
  patient_id INTEGER PRIMARY KEY,
  split TEXT NOT NULL CHECK(split IN ('train','validation','test'))
);
CREATE TABLE IF NOT EXISTS images (
  image_id TEXT PRIMARY KEY NOT NULL,
  patient_id INTEGER NOT NULL REFERENCES patients(patient_id)
);
CREATE TABLE IF NOT EXISTS image_labels (
  image_id TEXT NOT NULL REFERENCES images(image_id),
  label TEXT NOT NULL,
  PRIMARY KEY(image_id, label)
);
CREATE TABLE IF NOT EXISTS quarantine (
  fingerprint TEXT PRIMARY KEY NOT NULL,
  reason TEXT NOT NULL,
  raw_row TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_images_patient ON images(patient_id);
"""
REQUIRED = {"Image Index", "Patient ID", "Finding Labels"}

def split_for(patient_id):
    # Hash the patient once; never split an individual patient's images.
    bucket = int(hashlib.sha256(f"cxr-v1:{patient_id}".encode()).hexdigest()[:8], 16) % 100
    return "train" if bucket < 70 else "validation" if bucket < 85 else "test"

def load(csv_path, db_path):
    stats = dict(read=0, inserted=0, updated=0, unchanged=0, rejected=0)
    with open(csv_path, newline="", encoding="utf-8-sig") as source:
        rows = csv.DictReader(source)
        if not REQUIRED.issubset(rows.fieldnames or []):
            raise ValueError("Expected columns: " + ", ".join(sorted(REQUIRED)))
        db = sqlite3.connect(db_path)
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.executescript(SCHEMA)
            with db:
                db.execute("BEGIN IMMEDIATE")
                for row in rows:
                    stats["read"] += 1
                    image_id = (row.get("Image Index") or "").strip()
                    patient_id = (row.get("Patient ID") or "").strip()
                    labels = sorted({part.strip() for part in
                        (row.get("Finding Labels") or "").split("|") if part.strip()})
                    reason = None
                    if not image_id or "/" in image_id or chr(92) in image_id:
                        reason = "missing or invalid image ID"
                    elif not patient_id.isascii() or not patient_id.isdecimal() or not 0 < int(patient_id) < 2**63:
                        reason = "missing or invalid patient ID"
                    elif not labels or ("No Finding" in labels and len(labels) > 1):
                        reason = "missing or contradictory finding labels"
                    else:
                        patient = int(patient_id)
                        previous = db.execute(
                            "SELECT patient_id FROM images WHERE image_id=?", (image_id,)
                        ).fetchone()
                        if previous and previous[0] != patient:
                            reason = "conflicting patient for existing image ID"
                    if reason:
                        # Restrict audit payload to relevant fields, not extra CSV columns.
                        raw = json.dumps({key: row.get(key) for key in REQUIRED}, sort_keys=True)
                        key = hashlib.sha256(f"{reason}:{raw}".encode()).hexdigest()
                        db.execute("INSERT OR IGNORE INTO quarantine VALUES (?,?,?)",
                                   (key, reason, raw))
                        stats["rejected"] += 1
                        continue
                    old_labels = {r[0] for r in db.execute(
                        "SELECT label FROM image_labels WHERE image_id=?", (image_id,))}
                    if previous and old_labels == set(labels):
                        stats["unchanged"] += 1
                        continue
                    db.execute("INSERT OR IGNORE INTO patients VALUES (?,?)",
                               (patient, split_for(patient)))
                    db.execute("INSERT OR IGNORE INTO images VALUES (?,?)", (image_id, patient))
                    db.execute("DELETE FROM image_labels WHERE image_id=?", (image_id,))
                    db.executemany("INSERT INTO image_labels VALUES (?,?)",
                                   [(image_id, label) for label in labels])
                    stats["updated" if previous else "inserted"] += 1
        finally:
            db.close()
    return stats

def report(db_path):
    db = sqlite3.connect(db_path)
    try:
        return {
            "counts": {t: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                       for t in ("patients", "images", "image_labels", "quarantine")},
            "splits": [
                {"split": s, "patients": p, "images": n}
                for s, p, n in db.execute("""
                SELECT p.split, count(DISTINCT p.patient_id), count(i.image_id)
                FROM patients p JOIN images i USING(patient_id)
                GROUP BY p.split ORDER BY p.split""")],
            "labels": [
                {"split": s, "label": k, "images": n}
                for s, k, n in db.execute("""
                SELECT p.split, l.label, count(*)
                FROM image_labels l JOIN images i USING(image_id)
                JOIN patients p USING(patient_id)
                GROUP BY p.split, l.label ORDER BY p.split, l.label""")],
            "orphan_rows": len(db.execute("PRAGMA foreign_key_check").fetchall()),
        }
    finally:
        db.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_path", type=Path)
    parser.add_argument("--db", type=Path, default=Path("chestxray.sqlite"))
    args = parser.parse_args()
    print(json.dumps({"batch": load(args.csv_path, args.db), "warehouse": report(args.db)}, indent=2))


"""Tests for config, atomic JSON persistence, and storage stores."""

import tempfile
import unittest
import zipfile
from pathlib import Path

from PIL import Image

from clipboard_app.config import AppPaths, Settings, atomic_write_json, safe_read_json
from clipboard_app.storage import (
    AbbreviationStore,
    BackupManager,
    ImageStore,
    TextHistoryStore,
)


class TestConfigAndStorage(unittest.TestCase):
    def test_atomic_json_and_bak_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "data.json"
            atomic_write_json(p, {"a": 1})
            atomic_write_json(p, {"a": 2})
            self.assertEqual(safe_read_json(p, {}), {"a": 2})
            # Corrupt primary file; should recover from .bak
            p.write_text("{corrupt", encoding="utf-8")
            self.assertEqual(safe_read_json(p, {}), {"a": 1})

    def test_portable_vs_standard_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            port = AppPaths(portable=True, base_dir=Path(tmp))
            self.assertTrue(port.portable)
            self.assertEqual(port.data_dir, Path(tmp) / "data")
            std = AppPaths(portable=False, base_dir=Path(tmp))
            self.assertFalse(std.portable)
            self.assertEqual(std.data_dir.name, "ClipboardManager")

    def test_text_history_store(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = TextHistoryStore(Path(tmp) / "text.json", max_items=2)
            e1 = store.add("first")
            self.assertIsNotNone(e1)
            store.toggle_pin(e1.id)  # type: ignore[union-attr]
            store.add("second")
            store.add("third")
            store.add("fourth")
            items = store.search("")
            texts = [e.text for e in items]
            self.assertIn("first", texts)  # pinned item never evicted
            self.assertIn("fourth", texts)
            self.assertIn("third", texts)
            self.assertNotIn("second", texts)

            # Clear unpinned keeps pinned
            store.clear(include_pinned=False)
            self.assertEqual([e.text for e in store.search("")], ["first"])

    def test_abbreviation_store(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            abbr = AbbreviationStore(Path(tmp) / "abbr.json")
            abbr.set("addr", "123 Main St")
            self.assertEqual(abbr.match_suffix("my addr"), ("addr", "123 Main St"))
            self.assertIsNone(abbr.match_suffix("myaddr"))
            abbr.delete("addr")
            self.assertIsNone(abbr.get("addr"))

    def test_image_store_dedup_resize_monthly_and_archive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            idx = Path(tmp) / "idx.json"
            img_dir = Path(tmp) / "imgs"
            store = ImageStore(idx, img_dir, monthly_subfolders=True, max_dimension=100)

            im1 = Image.new("RGB", (200, 100), (255, 0, 0))
            e1 = store.save_image(im1)
            self.assertEqual((e1.width, e1.height), (100, 50))
            self.assertTrue(store.resolve_path(e1).exists())
            self.assertIn("/", e1.filename)

            # Identical image deduplicates
            e1_dup = store.save_image(im1)
            self.assertEqual(e1_dup.id, e1.id)
            self.assertEqual(store.count(), 1)

            im2 = Image.new("RGB", (60, 60), (0, 255, 0))
            store.save_image(im2)
            self.assertEqual(store.count(), 2)

            zp = Path(tmp) / "archive.zip"
            archived, _ = store.archive_to_zip(zp, keep_recent=1)
            self.assertEqual(archived, 1)
            self.assertEqual(store.count(), 1)
            with zipfile.ZipFile(zp, "r") as zf:
                self.assertEqual(len(zf.namelist()), 1)

    def test_backup_export_import(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t1 = TextHistoryStore(Path(tmp) / "t1.json")
            a1 = AbbreviationStore(Path(tmp) / "a1.json")
            s1 = Settings()
            e = t1.add("pinned snippet")
            t1.toggle_pin(e.id)  # type: ignore[union-attr]
            a1.set("sig", "Best regards")

            bpath = Path(tmp) / "backup.json"
            BackupManager.export_backup(bpath, t1, a1, s1)

            t2 = TextHistoryStore(Path(tmp) / "t2.json")
            a2 = AbbreviationStore(Path(tmp) / "a2.json")
            counts = BackupManager.import_backup(bpath, t2, a2)
            self.assertEqual(counts["text_entries"], 1)
            self.assertEqual(counts["abbreviations"], 1)
            self.assertTrue(t2.search("")[0].pinned)
            self.assertEqual(a2.get("sig"), "Best regards")


if __name__ == "__main__":
    unittest.main()

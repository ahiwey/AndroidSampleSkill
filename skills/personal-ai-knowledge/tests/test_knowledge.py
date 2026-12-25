"""All fixtures live under testdocs. No login, installed store or network needed."""
import datetime
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1]
SCRATCH = SKILL.parents[1] / "testdocs" / (str(datetime.date.today()) + "-knowledge-assistant")
sys.path[:0] = [str(SKILL / "scripts"), str(SKILL / "assets/runtime/System")]
import knowledge as app
import reading
import backup_stage
import backup_git
import backup_restic


class Knowledge(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=SCRATCH, prefix="knowledge-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.mem = reading.ensure_memory(reading.work(self.root))
        self.date = reading.today().isoformat()
        self.daily = self.root / app.DAILY
        self.daily.mkdir(parents=True)
        self.file = self.daily / f"{self.date}-文章-测试.md"
        self.row = dict(date=self.date, type="文章", file=self.file.relative_to(self.root).as_posix(),
                        topic_id="test", title="测试", dim="time", model="fixture")
        self.history = self.mem / "history.jsonl"

    def publish(self, root, date, action):
        self.assertEqual((root, str(date), action), (self.root, self.date, "trial"))
        self.file.write_text("# 测试\n" + self.date + "\n## 阅读反馈\n## 参考来源\n## 参考答案\n## 试着判断\n", encoding="utf8")
        original = self.file.read_text(encoding="utf8")
        self.row["digest"] = reading.sha(original)
        reading.atomic_json(reading.work(root) / "work" / self.date / "ready.json",
                            dict(record=self.row, content=original))
        self.history.write_text(json.dumps(self.row) + "\n", encoding="utf8")
        return dict(status="published")

    def test_early_and_repeat_keep_feedback(self):
        with patch.object(reading, "execute", side_effect=self.publish) as run:
            result = app.generate(self.root, reading, "文章")
            self.assertEqual(result["status"], "published")
            with self.file.open("a", encoding="utf8") as f:
                f.write("### 个人备注\n保留我")
            before = self.file.read_bytes(), self.history.read_bytes()
            self.assertTrue(app.generate(self.root, reading, "文章")["generated_today"])
            self.assertEqual(run.call_count, 1)
            self.assertEqual((self.file.read_bytes(), self.history.read_bytes()), before)
        with patch.object(reading, "library", return_value="unchanged"):
            self.assertEqual(reading.execute(self.root, reading.today(), "daily")["status"], "existing")

    def test_edited_body_with_valid_headings_stops(self):
        self.publish(self.root, reading.today(), "trial")
        with self.file.open("r", encoding="utf8") as f:
            edited = f.read().replace("## 阅读反馈", "正文被修改\n## 阅读反馈")
        self.file.write_text(edited, encoding="utf8")
        with self.assertRaisesRegex(ValueError, "daily_file_inconsistent"):
            app.generate(self.root, reading, "文章")

    def test_orphan_article_preserved(self):
        self.file.write_bytes(b"original")
        with patch.object(reading, "execute") as run, self.assertRaises(FileExistsError):
            app.generate(self.root, reading, "文章")
        run.assert_not_called()
        self.assertEqual(self.file.read_bytes(), b"original")

    def test_missing_and_duplicate_fail_closed(self):
        with patch.object(reading, "execute") as run:
            for n in (1, 2):
                self.history.write_text((json.dumps(self.row) + "\n") * n, encoding="utf8")
                with self.assertRaises(ValueError):
                    app.generate(self.root, reading, "文章")
            run.assert_not_called()

    def test_shared_lock(self):
        with reading.lock(reading.work(self.root)) as ok:
            self.assertTrue(ok)
            with self.assertRaisesRegex(RuntimeError, "busy"):
                app.generate(self.root, reading, "文章")

    def test_program_conflict(self):
        shutil.copytree(app.TEMPLATE, self.root / "System")
        self.assertFalse(app.verify_code(self.root))
        (self.root / "System/reading_writer.py").write_bytes(b"# different")
        with self.assertRaisesRegex(ValueError, "runtime_changed"):
            app.verify_code(self.root)

    def test_new_target_gates_and_backup_filters(self):
        markers = Path("PrivateData/blindspot/memory")
        self.assertTrue(backup_stage.approved(markers / "assistant.json"))
        for name in ("assistant.json.tmp", "config.json", "assistant.json.bak"):
            self.assertFalse(backup_stage.approved(markers / name))
        self.assertFalse(backup_stage.approved(Path("Assistant/config.json")))
        self.assertFalse(backup_git.PIN)
        self.assertIsNone(backup_restic.REPO)
        with self.assertRaises(backup_restic.Refused):
            backup_git.guard()
        for suffix in (".mp4", ".srt"):
            f = Path(f"2026-12-24-视频-测试{suffix}")
            self.assertTrue(backup_stage.approved(app.DAILY / f))
            self.assertFalse(backup_stage.approved(Path("KnowledgeVault") / f))
            self.assertFalse(backup_stage.approved(app.DAILY / ("other" + suffix)))
        self.assertFalse(backup_stage.approved(Path("KnowledgeVault/.obsidian/workspace.json")))


if __name__ == "__main__":
    unittest.main()

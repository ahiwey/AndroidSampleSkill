"""Offline media tests. The renderer uses Pillow, imageio-ffmpeg and Windows fonts."""
import datetime as dt
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1]
SCRATCH = SKILL.parents[1] / "testdocs" / (str(dt.date.today()) + "-knowledge-assistant")
sys.path[:0] = [str(SKILL / path) for path in ("scripts", "assets/runtime/System", "vendor")]
import media
from media import reading

DAY = dt.date(2026, 12, 24)
MARKER = "PERSONAL_SENTINEL_234"
IMAGE = dict(supported=True, title="两个班进步，全校也进步吗？", subtitle="比平均分，先看看每个班有多少人。",
             question="固定两个班的占比，结果会变吗？",
             block1="假设甲乙两班的平均分都提高了。", block2="如果高分班的人数占比从九成降到一成呢？",
             block3="先把每班均分乘以人数占比，再加起来。", block4="占比固定时，两个班都进步，全校均分也提高。",
             block5="比较两个月的订单均价时，先看看商品类别占比。")
VIDEO = dict(supported=True, title="免费的午餐，有成本吗？",
             scene1=dict(heading="午餐不花钱", first="假设有家餐厅免费送午餐，你会去排队吗？", second="别急着出发，先看看排队要花多少时间。"),
             scene2=dict(heading="放弃的一小时", first="假设排队一小时，就赶不上朋友的演出。", second="你原本最想去听的那场演出，也有价值。"),
             scene3=dict(heading="机会成本", first="做出选择时，最好的备选方案就被放弃了。", second="被放弃的最佳选择的价值，就是机会成本。"),
             scene4=dict(heading="别把所有选项相加", first="这一小时可以听演出，也可以在家休息。", second="两件事无法同时做到，就不能把价值相加。"),
             scene5=dict(heading="先写下另一种选择", first="下次再遇到免费活动，想想还有什么可做。", second="如果没去参加活动，你最想把时间用在哪里？"))


def fixture_sources(key, folder):
    pair = reading.curated()[key]
    reading.atomic_json(folder / "sources.json", dict(key=key, sources=pair, proof=[{}, {}]))
    return pair


class MediaTest(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=SCRATCH, prefix="media-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.mem = reading.ensure_memory(reading.work(self.root))
        profile, _ = reading.read_state(self.mem)
        reading.atomic_json(self.mem / "profile.json", dict(profile, interests=[MARKER]))
        original = reading.scores

        def scores(*args):
            candidates = {p["base"]: p for p in original(*args)}
            return [dict(candidates[k], focus=[MARKER]) for k in ("statistics-simpson", "economics-opportunity")
                    if k in candidates]

        self.enterContext(patch.object(reading, "today", return_value=DAY))
        self.enterContext(patch.object(reading, "scores", side_effect=scores))
        self.enterContext(patch.object(reading, "review_sources", side_effect=fixture_sources))
        self.client = self.enterContext(patch.object(media, "Client")).return_value
        self.client.model = "offline-fixture"
        self.decisions = {key: True for key in media.REVIEW["properties"]}

        def ask(prompt, schema):
            self.assertNotIn(MARKER, prompt)
            self.assertNotIn("https://", prompt)
            self.assertNotIn(str(self.root), prompt)
            if schema == media.REVIEW:
                return self.decisions
            return IMAGE if schema == media.FORMAT["图"] else VIDEO

        self.client.ask.side_effect = ask

    def test_render_recover_and_verify(self):
        # Simulate a crash after moving the PNG but before updating history.
        with patch.object(reading, "archive", side_effect=InterruptedError):
            with self.assertRaises(InterruptedError):
                media.generate(self.root, "图")
        image = media.generate(self.root, "图")
        self.assertEqual(self.client.ask.call_count, 2)
        video = media.generate(self.root, "视频")
        self.assertNotEqual(image["topic_id"], video["topic_id"])
        moved = self.root / "restored"
        shutil.copytree(self.root / media.DAILY, moved / media.DAILY)
        for row in (image, video):
            self.assertEqual(row["status"], "published")
            self.assertTrue(media.verify(moved, row))
            self.assertFalse(media.verify(moved, dict(row, file="../elsewhere")))
            self.assertEqual(media.generate(self.root, row["type"])["status"], "existing")
        self.assertEqual(len(reading.read_state(self.mem)[1]), 2)
        self.assertEqual(self.client.ask.call_count, 4)
        sidecar = self.root / video["subtitle"]
        captions = sidecar.read_text(encoding="utf8")
        self.assertEqual(captions.count(" --> "), 10)
        self.assertIn("00:00:54,000 --> 00:01:00,000", captions)
        sidecar.write_text("manual edit", encoding="utf8")
        self.assertFalse(media.verify(self.root, video))
        with self.assertRaises(ValueError):
            media.generate(self.root, "视频")
        self.assertEqual(sidecar.read_text(encoding="utf8"), "manual edit")

    def test_untracked_file_never_replaced(self):
        folder = self.root / media.DAILY
        folder.mkdir(parents=True)
        existing = folder / f"{DAY}-视频-手工保存.srt"
        existing.write_bytes(b"mine")
        with self.assertRaises(FileExistsError):
            media.generate(self.root, "视频")
        self.assertEqual(existing.read_bytes(), b"mine")
        self.client.ask.assert_not_called()

    def test_review_and_evidence_fail_closed(self):
        self.decisions["accurate"] = False
        with self.assertRaisesRegex(ValueError, "review rejected"):
            media.generate(self.root, "图")
        with patch.object(reading, "review_sources", side_effect=lambda k, _: reading.curated()[k]):
            with self.assertRaisesRegex(ValueError, "missing evidence"):
                media.generate(self.root, "视频")
        self.assertEqual(self.client.ask.call_count, 2)
        self.assertEqual(reading.read_state(self.mem)[1], [])
        self.assertFalse(list((self.root / media.DAILY).iterdir()))

    def test_conflict_before_publication_does_not_replace(self):
        relative = media._relative(str(DAY), "视频", VIDEO["title"])

        def conflicting_render(mode, draft, output):
            output.write_bytes(b"mock")
            output.with_suffix(".srt").write_bytes(b"mock")
            (self.root / relative.with_suffix(".srt")).write_bytes(b"manual")

        with patch.object(media, "_render", side_effect=conflicting_render):
            with self.assertRaises(FileExistsError):
                media.generate(self.root, "视频")
        self.assertFalse((self.root / relative).exists())
        self.assertEqual((self.root / relative.with_suffix(".srt")).read_bytes(), b"manual")
        self.assertFalse(reading.read_state(self.mem)[1])

    def test_midnight_cancels_publication(self):
        def midnight(mode, draft, output):
            output.write_bytes(b"simulated")
            reading.today.return_value = DAY + dt.timedelta(days=1)

        with patch.object(media, "_render", side_effect=midnight):
            with self.assertRaisesRegex(ValueError, "changed day"):
                media.generate(self.root, "图")
        self.assertFalse(reading.read_state(self.mem)[1])
        self.assertFalse(list((self.root / media.DAILY).iterdir()))

    def test_changed_staging_is_not_published(self):
        def render(mode, draft, output):
            output.write_bytes(b"pending")

        with patch.object(media, "_render", side_effect=render), patch.object(
                media, "_commit", side_effect=InterruptedError):
            with self.assertRaises(InterruptedError):
                media.generate(self.root, "图")
        staged = next(reading.work(self.root).glob("media/*/图/stage-*/output.png"))
        staged.write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError, "staged media changed"):
            media.generate(self.root, "图")
        self.assertEqual(self.client.ask.call_count, 2)
        self.assertFalse(reading.read_state(self.mem)[1])
        self.assertFalse(list((self.root / media.DAILY).iterdir()))


if __name__ == "__main__":
    unittest.main()

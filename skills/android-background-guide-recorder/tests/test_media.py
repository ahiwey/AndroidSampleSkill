"""Exercise the installed FFmpeg, without a phone, network, or external fixtures."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import main
import media


class MediaTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="guide-media-")
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.raw = self.folder / "raw.mp4"
        self.out = self.folder / "candidate.mp4"

    def make_video(self, source, audio=False):
        cmd = [media.ffmpeg(), "-hide_banner", "-loglevel", "error", "-n", "-f", "lavfi", "-i", source]
        if audio:
            cmd += ["-f", "lavfi", "-i", "anullsrc", "-shortest"]
        subprocess.run([*cmd, "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                        "-movflags", "+faststart", self.raw], timeout=20, check=True)

    def test_gestures_leave_no_graphics_in_processed_video(self):
        self.make_video("color=gray:s=720x1280:r=24:d=6", audio=True)
        events = [dict(t=1.5, x=360, y=320),
                  dict(t=3, x=180, y=920, x2=540, y2=440, duration=1)]
        report = self.folder / "report.json"
        report.write_text(json.dumps(dict(feature="lock", device=dict(width=720, height=1280),
                                          events=events)), encoding="utf-8")
        main.process(self.folder)
        state = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(state["render_profile"], main.PROFILE)
        self.assertEqual(state["raw_sha256"], main.digest(self.raw))
        self.assertFalse(state["reviewed"])
        self.assertFalse(state["video"]["errors"])
        encoded = self.folder / "QRingPro_galaxy10_lock_zh.mp4"
        # A constant gray input must stay uniform through both taps and swipes.
        samples = subprocess.check_output([
            media.ffmpeg(), "-v", "error", "-i", encoded, "-vf", "scale=180:-2,format=gray",
            "-f", "rawvideo", "-"], timeout=15)
        self.assertEqual(len(samples), state["video"]["frames"] * 180 * 320)
        self.assertLessEqual(max(samples) - min(samples), 2)

    def test_trim_and_scale(self):
        self.make_video("color=gray:s=720x1280:r=24:d=6", audio=True)
        media.render(self.raw, self.out, start=.5, end=5.5, width=360)
        info = media.inspect(self.out)
        self.assertFalse(info["errors"], info)
        self.assertEqual((info["width"], info["height"], info["frames"]), (360, 640, 150))
        sheet = self.folder / "contact.jpg"
        media.preview(self.out, sheet)
        self.assertTrue(sheet.read_bytes().startswith(b"\xff\xd8"))
        previous = self.out.read_bytes()
        with self.assertRaises(FileExistsError):
            media.render(self.raw, self.out, .5, 5.5, 360)
        self.assertEqual(self.out.read_bytes(), previous)

    def test_black_tail_and_freeze(self):
        self.make_video("color=gray:s=180x320:r=30:d=4,tpad=stop_mode=add:stop_duration=0.8")
        info = media.inspect(self.raw)
        self.assertTrue(any("Black" in issue for issue in info["errors"]))
        self.assertAlmostEqual(info["black"][0][0], 4, delta=.05)
        self.assertAlmostEqual(info["black"][0][1], 4.8, delta=.05)
        self.assertTrue(info["freezes"])
        media.render(self.raw, self.out, 0, 3.8, 180)
        self.assertEqual(media.inspect(self.out)["errors"], [])

    def test_invalid_parameters_and_corrupt_video(self):
        self.raw.write_bytes(b"not a video")
        self.assertTrue(media.inspect(self.raw)["errors"])
        self.raw.unlink()
        self.make_video("color=gray:s=180x320:r=30:d=1")
        for start, end, width in [(-.1, .6, 180), (.7, .2, 180), (.2, 4, 180), (.2, .8, 179)]:
            with self.assertRaises(ValueError):
                media.render(self.raw, self.out, start, end, width)
            self.assertFalse(self.out.exists())
        media.render(self.raw, self.out, .1, 1.5, 180)
        self.assertAlmostEqual(media.probe(self.out)["duration"], 1.4, delta=.05)


if __name__ == "__main__":
    unittest.main()

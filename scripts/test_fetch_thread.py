#!/usr/bin/env python3
"""Tests for fetch_thread.extract_final_frame.

Deterministic and local: a 1s testsrc clip is generated with ffmpeg, then the
last frame is extracted and checked to differ from the first frame. No network.

Run: python3 -m unittest test_fetch_thread
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fetch_thread import extract_final_frame, status_url  # noqa: E402

FFMPEG = shutil.which("ffmpeg")


class StatusUrlTests(unittest.TestCase):
    """Regression: the source URL must carry the post's real author.

    The URL used to hardcode @SemiAnalysis_, so reports for any other author
    linked to the wrong account.
    """

    def test_uses_given_author_and_id(self):
        self.assertEqual(
            status_url("bcherny", "2135821781680509089"),
            "https://x.com/bcherny/status/2135821781680509089",
        )

    def test_does_not_hardcode_another_author(self):
        url = status_url("bcherny", "2135821781680509089")
        self.assertNotIn("SemiAnalysis_", url)


@unittest.skipUnless(FFMPEG, "ffmpeg not installed")
class ExtractFinalFrameTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="xtr-test-")
        self.video = os.path.join(self.dir, "clip.mp4")
        self.first = os.path.join(self.dir, "first.jpg")
        self.last = os.path.join(self.dir, "last.jpg")
        subprocess.run(
            [FFMPEG, "-v", "error", "-f", "lavfi",
             "-i", "testsrc=duration=1:size=64x64:rate=10",
             "-pix_fmt", "yuv420p", self.video, "-y"],
            capture_output=True, check=True, timeout=30,
        )
        subprocess.run(
            [FFMPEG, "-v", "error", "-ss", "0", "-i", self.video,
             "-frames:v", "1", self.first, "-y"],
            capture_output=True, check=True, timeout=30,
        )

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_extracts_last_frame(self):
        self.assertTrue(extract_final_frame(self.video, self.last))
        self.assertGreater(os.path.getsize(self.last), 1000)
        with open(self.first, "rb") as f:
            first_bytes = f.read()
        with open(self.last, "rb") as f:
            last_bytes = f.read()
        self.assertNotEqual(first_bytes, last_bytes)

    def test_missing_ffmpeg_returns_false(self):
        self.assertFalse(
            extract_final_frame(self.video, self.last, ffmpeg="/nonexistent/ffmpeg")
        )
        self.assertFalse(os.path.exists(self.last))

    def test_invalid_video_returns_false(self):
        junk = os.path.join(self.dir, "junk.mp4")
        with open(junk, "wb") as f:
            f.write(b"not a video")
        self.assertFalse(extract_final_frame(junk, self.last))
        self.assertFalse(os.path.exists(self.last))


if __name__ == "__main__":
    unittest.main()

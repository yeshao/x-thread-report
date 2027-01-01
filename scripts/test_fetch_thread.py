#!/usr/bin/env python3
"""Tests for fetch_thread: chain building and final-frame extraction.

Deterministic and local. Chain tests are pure; frame tests generate a 1s
testsrc clip with ffmpeg and check the last frame differs from the first. No
network.

Run: python3 -m unittest test_fetch_thread
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fetch_thread import build_chain, extract_final_frame, status_url  # noqa: E402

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


def post(tid, reply_to=None, ms=None, author="bcherny"):
    return {
        "id": tid,
        "author": author,
        "reply_to": reply_to,
        "created_ms": ms if ms is not None else int(tid) * 1000,
        "text": "",
        "media": [],
    }


class BuildChainTests(unittest.TestCase):
    """Regression: the fetched chain must contain only the thread itself.

    The status page exposes other posts by the same author ("More from this
    author", quoted tweets, older standalone posts). The old safety net
    appended all of them, so a report could present an unrelated -- often
    older -- tweet as part of the thread. Reproduced on
    https://x.com/BHolmesDev/status/2138680056377401591, which pulled in a
    standalone post from 16 days earlier.
    """

    def test_follows_the_reply_chain(self):
        root = post("300", ms=3000)
        posts = {
            "300": root,
            "301": post("301", reply_to="300", ms=3100),
            "302": post("302", reply_to="301", ms=3200),
        }
        self.assertEqual(
            [p["id"] for p in build_chain(root, posts)], ["300", "301", "302"]
        )

    def test_skips_a_post_that_is_not_a_reply(self):
        root = post("2138680056377401591", ms=1798736034000)
        posts = {
            root["id"]: root,
            "2132853493459484988": post(
                "2132853493459484988", reply_to=None, ms=1797346873000
            ),
        }
        self.assertEqual([p["id"] for p in build_chain(root, posts)], [root["id"]])

    def test_skips_an_older_post_that_replies_to_the_root(self):
        """A reply to the root that predates it is a different conversation."""
        root = post("300", ms=3000)
        posts = {"300": root, "299": post("299", reply_to="300", ms=2000)}
        self.assertEqual([p["id"] for p in build_chain(root, posts)], ["300"])

    def test_skips_a_reply_to_an_earlier_post(self):
        """Once the chain has moved on, a second reply to an earlier post is
        not the thread's next entry."""
        root = post("300", ms=3000)
        posts = {
            "300": root,
            "301": post("301", reply_to="300", ms=3100),
            "302": post("302", reply_to="301", ms=3200),
            "303": post("303", reply_to="301", ms=3300),
        }
        self.assertEqual(
            [p["id"] for p in build_chain(root, posts)], ["300", "301", "302"]
        )

    def test_continues_the_chain_when_the_first_walk_misses_a_post(self):
        """The second pass attaches a reply that answers the current tail."""
        root = post("300", ms=3000)
        posts = {
            "300": root,
            "302": post("302", reply_to="301", ms=3200),
            "301": post("301", reply_to="300", ms=3100),
        }
        self.assertEqual(
            [p["id"] for p in build_chain(root, posts)], ["300", "301", "302"]
        )


if __name__ == "__main__":
    unittest.main()

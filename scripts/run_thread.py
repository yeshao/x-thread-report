#!/usr/bin/env python3
"""
run_thread.py — unified entry point for X/Twitter threads.

Fetches the thread once, detects (or accepts) an output mode, and produces:

  report  a merged long-form report PNG (text + images at their positions)
  stitch  one tall PNG containing only the photos, in post/media order
  hybrid  both of the above in one output directory

Mode selection:
  --mode auto (default) inspects --intent (the user's original wording) and
  picks report / stitch / hybrid. Explicit --mode overrides detection.

Usage:
    python3 run_thread.py "<status-url-or-id>" \
        --intent "把这些图竖向拼接成一张" [-o OUTDIR] [options]
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

DEFAULT_PROXY = os.environ.get("DSH_X_PROXY", "http://127.0.0.1:7897")

MODES = ("auto", "report", "stitch", "hybrid")

STITCH_WORDS = [
    "拼接", "串行", "竖向拼", "纵向拼", "合并成一张", "拼成一张", "叠在一起", "拼在一起",
    "长图", "竖图", "拼图",
    "stitch", "concat", "stack", "vertical image", "vertically",
    "merge the image", "merge images", "combine the image", "combine images",
    "into one image", "into a single image", "one tall image", "single tall image",
]

REPORT_WORDS = [
    "报告", "汇总", "整理", "完整", "长文", "阅读版", "存档", "摘要",
    "report", "summary", "digest", "full thread", "document", "pdf",
]

HYBRID_WORDS = [
    "hybrid", "混合", "两者都要", "两种都要", "图和文", "图文都要",
    "both modes", "both outputs", "报告和拼接", "报告加长图",
]


def log(msg):
    print(f"[run_thread] {msg}", file=sys.stderr)


def detect_mode(intent):
    """Pick report/stitch/hybrid from the user's wording. Returns (mode, reason)."""
    text = (intent or "").lower()
    if not text.strip():
        return "report", "no intent given; defaulting to report"
    if any(w.lower() in text for w in HYBRID_WORDS):
        return "hybrid", "explicit hybrid wording"
    s = sum(1 for w in STITCH_WORDS if w.lower() in text)
    r = sum(1 for w in REPORT_WORDS if w.lower() in text)
    if s and r:
        return "hybrid", f"mixed signals (stitch={s}, report={r})"
    if s:
        return "stitch", f"stitch signals ({s})"
    if r:
        return "report", f"report signals ({r})"
    return "report", "no clear signal; defaulting to report"


def run(cmd, **kw):
    log("$ " + " ".join(str(x) for x in cmd))
    return subprocess.run(cmd, **kw)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("status", help="status URL or numeric tweet id")
    ap.add_argument("--intent", default=None,
                    help="the user's original request wording, used for mode detection")
    ap.add_argument("--mode", choices=MODES, default="auto",
                    help="output mode (default: auto-detect from --intent)")
    ap.add_argument("-o", "--outdir", default=None,
                    help="output directory (default: ./xthread_<root-id>)")
    ap.add_argument("--proxy", default=DEFAULT_PROXY)
    ap.add_argument("--skip-fetch", action="store_true",
                    help="reuse an existing <outdir>/thread.json instead of fetching")
    ap.add_argument("--filename-base", default=None,
                    help="basename for outputs (default: <root-id>)")
    # report options (forwarded to build_report.py)
    ap.add_argument("--pdf", action="store_true", help="also render a PDF (report/hybrid)")
    ap.add_argument("--html", action="store_true", help="keep the intermediate HTML")
    ap.add_argument("--report-width", type=int, default=900, help="report PNG width")
    # stitch options (forwarded to stitch_images.py)
    ap.add_argument("--stitch-mode", choices=["width", "none"], default="width",
                    help="stitch scaling mode (default: width)")
    ap.add_argument("--gap", type=int, default=0, help="stitch gap in pixels")
    ap.add_argument("--background", default="#ffffff", help="stitch background colour")
    ap.add_argument("--video-poster", action="store_true",
                    help="include video poster frames in the stitch")
    args = ap.parse_args()

    here = os.path.dirname(os.path.abspath(__file__))
    fetch_script = os.path.join(here, "fetch_thread.py")
    report_script = os.path.join(here, "build_report.py")
    stitch_script = os.path.join(here, "stitch_images.py")

    outdir = args.outdir
    thread_json = os.path.join(outdir, "thread.json") if outdir else None

    if not args.skip_fetch:
        if not outdir:
            probe = tempfile.mkdtemp(prefix="xthread-probe-")
            r = run([sys.executable, fetch_script, args.status, "-o", probe,
                     "--proxy", args.proxy], capture_output=True, text=True, timeout=600)
            sys.stderr.write(r.stderr or "")
            if r.returncode != 0:
                raise SystemExit(f"fetch_thread failed (exit {r.returncode})")
            with open(os.path.join(probe, "thread.json"), encoding="utf-8") as fh:
                root_id = json.load(fh).get("root_id")
            outdir = os.path.join(os.getcwd(), f"xthread_{root_id}")
            if os.path.abspath(probe) != os.path.abspath(outdir):
                if os.path.isdir(outdir):
                    shutil.rmtree(outdir)
                shutil.copytree(probe, outdir)
                shutil.rmtree(probe, ignore_errors=True)
        else:
            r = run([sys.executable, fetch_script, args.status, "-o", outdir,
                     "--proxy", args.proxy], timeout=600)
            if r.returncode != 0:
                raise SystemExit(f"fetch_thread failed (exit {r.returncode})")
        thread_json = os.path.join(outdir, "thread.json")

    if not thread_json or not os.path.exists(thread_json):
        raise SystemExit(f"thread data not found: {thread_json}")
    with open(thread_json, encoding="utf-8") as fh:
        payload = json.load(fh)

    mode = args.mode
    if mode == "auto":
        mode, reason = detect_mode(args.intent)
        log(f"auto-detected mode '{mode}' ({reason})")
    else:
        log(f"mode '{mode}' set explicitly")

    base = args.filename_base or payload.get("root_id") or "thread"
    outputs = []

    if mode in ("stitch", "hybrid"):
        cmd = [sys.executable, stitch_script, "--thread", outdir,
               "--filename", f"{base}-stitched",
               "--proxy", args.proxy,
               "--mode", args.stitch_mode,
               "--gap", str(args.gap),
               "--background", args.background]
        if args.video_poster:
            cmd.append("--video-poster")
        r = run(cmd, capture_output=True, text=True, timeout=900)
        sys.stderr.write(r.stderr or "")
        if r.returncode != 0:
            raise SystemExit(f"stitch_images failed (exit {r.returncode})")
        outputs.append(r.stdout.strip().splitlines()[-1])

    if mode in ("report", "hybrid"):
        cmd = [sys.executable, report_script, "--thread", outdir,
               "--filename", f"{base}-report",
               "--width", str(args.report_width)]
        if args.pdf:
            cmd.append("--pdf")
        if args.html:
            cmd.append("--html")
        r = run(cmd, capture_output=True, text=True, timeout=900)
        sys.stderr.write(r.stderr or "")
        if r.returncode != 0:
            raise SystemExit(f"build_report failed (exit {r.returncode})")
        for cand in (f"{base}-report.png", f"{base}-report.pdf", f"{base}-report.html"):
            p = os.path.join(outdir, cand)
            if os.path.exists(p):
                outputs.append(p)

    log(f"done ({mode}); {len(outputs)} file(s) in {outdir}")
    for p in outputs:
        print(p)
    return 0


if __name__ == "__main__":
    sys.exit(main())

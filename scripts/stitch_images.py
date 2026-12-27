#!/usr/bin/env python3
"""
stitch_images.py — stitch every photo of a fetched thread into one tall PNG.

Works on a directory produced by fetch_thread.py (thread.json + assets/).
Originals are downloaded at their native resolution when missing or broken,
then concatenated vertically in post/media order.

Usage:
    python3 stitch_images.py --thread <dir> [--filename NAME] [options]
"""

import argparse
import json
import os
import shutil
import subprocess
import sys

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")

DEFAULT_PROXY = os.environ.get("DSH_X_PROXY", "http://127.0.0.1:7897")


def log(msg):
    print(f"[stitch_images] {msg}", file=sys.stderr)


# --------------------------------------------------------------------------
# Interpreter bootstrap: Pillow is only needed here, so re-exec with an
# interpreter that has it when the current one does not.
# --------------------------------------------------------------------------

def _has_pillow(py):
    try:
        r = subprocess.run([py, "-c", "import PIL"], capture_output=True, timeout=30)
        return r.returncode == 0
    except Exception:
        return False


def ensure_pillow():
    try:
        import PIL  # noqa: F401
        return
    except ImportError:
        pass
    candidates = [
        os.environ.get("DSH_PYTHON"),
        os.path.expanduser("~/.dsh/dsh-runtimes/dsh-primary-runtime/dependencies/python/bin/python3"),
        shutil.which("python3"),
        shutil.which("python"),
    ]
    for py in candidates:
        if py and os.path.exists(py) and _has_pillow(py):
            log(f"re-executing with Pillow-enabled interpreter: {py}")
            os.execv(py, [py, os.path.abspath(__file__)] + sys.argv[1:])
    raise SystemExit(
        "Pillow is required for stitching. Set DSH_PYTHON to a Python that can import PIL."
    )


ensure_pillow()

from PIL import Image  # noqa: E402


# --------------------------------------------------------------------------
# Asset resolution / download
# --------------------------------------------------------------------------

def curl_download(url, dest, proxy, timeout=90):
    cmd = ["curl", "-sS", "-m", str(timeout), "-x", proxy,
           "-A", UA, "-o", dest, url]
    r = subprocess.run(cmd, capture_output=True, timeout=timeout + 20)
    return r.returncode == 0 and os.path.exists(dest) and os.path.getsize(dest) > 1000


def valid_image(path):
    try:
        with Image.open(path) as im:
            im.load()
        return True
    except Exception:
        return False


def media_candidates(url):
    """Candidate pbs.twimg.com URLs in preference order."""
    base = url.split("?", 1)[0].rstrip("/")
    ext = os.path.splitext(base)[1].lower()
    if ext == ".png":
        return [base + "?format=png&name=orig",
                base + "?format=png&name=large",
                base + "?format=jpg&name=orig"]
    if ext in (".jpg", ".jpeg"):
        return [base + "?format=jpg&name=orig",
                base + "?format=jpg&name=large",
                base + "?format=png&name=orig"]
    return [base + "?format=jpg&name=orig",
            base + "?format=png&name=orig",
            base + ".jpg?format=jpg&name=orig",
            base + ".png?format=png&name=orig"]


def resolve_asset(m, name_prefix, assets_dir, proxy):
    """Return a readable local path for media entry *m*, downloading if needed."""
    existing = m.get("file")
    if existing:
        p = os.path.join(assets_dir, existing)
        if os.path.exists(p) and os.path.getsize(p) > 1000 and valid_image(p):
            return p
    for url in media_candidates(m.get("url") or ""):
        ext = "png" if "format=png" in url else "jpg"
        dest = os.path.join(assets_dir, f"{name_prefix}.{ext}")
        if os.path.exists(dest):
            os.remove(dest)
        if curl_download(url, dest, proxy) and valid_image(dest):
            m["file"] = os.path.basename(dest)
            return dest
        if os.path.exists(dest):
            os.remove(dest)
    return None


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--thread", required=True, help="directory containing thread.json")
    ap.add_argument("--proxy", default=DEFAULT_PROXY)
    ap.add_argument("--filename", default=None,
                    help="output basename (default <root-id>-stitched)")
    ap.add_argument("--mode", choices=["width", "none"], default="width",
                    help="'width' scales every photo to the widest one (default); "
                         "'none' keeps native sizes on a shared-width canvas")
    ap.add_argument("--width", type=int, default=None,
                    help="force the canvas width in pixels (default: widest source)")
    ap.add_argument("--gap", type=int, default=0,
                    help="vertical gap in pixels between photos (default: 0)")
    ap.add_argument("--background", default="#ffffff",
                    help="canvas background colour (default: #ffffff)")
    ap.add_argument("--video-poster", action="store_true",
                    help="also append video poster frames; videos are never embedded")
    args = ap.parse_args()

    thread_dir = os.path.abspath(args.thread)
    with open(os.path.join(thread_dir, "thread.json"), encoding="utf-8") as fh:
        payload = json.load(fh)

    assets_dir = os.path.join(thread_dir, "assets")
    os.makedirs(assets_dir, exist_ok=True)

    jobs = []
    missing = 0
    for post in payload.get("posts") or []:
        pid = post.get("id")
        for idx, m in enumerate(post.get("media") or [], 1):
            kind = m.get("kind")
            if kind == "photo":
                path = resolve_asset(m, f"{pid}_{idx}", assets_dir, args.proxy)
            elif kind in ("video", "gif") and args.video_poster and m.get("poster"):
                poster = dict(m)
                poster["url"] = m["poster"]
                path = resolve_asset(poster, f"{pid}_v{idx}", assets_dir, args.proxy)
            else:
                log(f"skip {kind} media (pass --video-poster to include posters): {m.get('url')}")
                continue
            if not path:
                log(f"WARNING: could not download media: {m.get('url')}")
                missing += 1
                continue
            jobs.append((post, idx, m, path))

    if not jobs:
        raise SystemExit("no downloadable photos found in this thread")

    images = []
    for _post, _idx, _m, path in jobs:
        with Image.open(path) as im:
            images.append(im.convert("RGB"))

    native_w = max(im.width for im in images)
    canvas_w = args.width or native_w
    placed = []
    for im in images:
        if args.mode == "none" or im.width == canvas_w:
            placed.append((im, 0))
        else:
            h = round(im.height * canvas_w / im.width)
            placed.append((im.resize((canvas_w, h), Image.LANCZOS), 0))

    total_h = sum(im.height for im, _ in placed) + args.gap * (len(placed) - 1)
    canvas = Image.new("RGB", (canvas_w, total_h), args.background)
    y = 0
    for im, xoff in placed:
        canvas.paste(im, (xoff, y))
        y += im.height + args.gap

    name = args.filename or f"{payload.get('root_id') or 'thread'}-stitched"
    if name.lower().endswith(".png"):
        name = name[:-4]
    out_path = os.path.join(thread_dir, name + ".png")
    canvas.save(out_path)

    with open(os.path.join(thread_dir, "thread.json"), "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)

    log(f"{len(images)} photos -> {canvas_w}x{total_h}")
    if missing:
        log(f"{missing} media item(s) could not be downloaded and were skipped")
    print(out_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())

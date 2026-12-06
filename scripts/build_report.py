#!/usr/bin/env python3
"""
build_report.py — turn fetch_thread.py output into a full-length PNG report.

Default outputs:
    <thread-dir>/<name>.png    full-length screenshot of the merged report

Optional:
    --html                     also save the intermediate self-contained HTML
    --pdf                      also render a PDF via headless Chrome
    --no-png                   skip the PNG screenshot
    --width N                  screenshot width in pixels (default 900)
"""

import argparse
import base64
import datetime as dt
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
]


def log(msg):
    print(f"[build_report] {msg}", file=sys.stderr)


def find_chrome(explicit=None):
    if explicit:
        return explicit
    for c in CHROME_CANDIDATES:
        if os.path.exists(c):
            return c
    return shutil.which("google-chrome") or shutil.which("chromium")


def data_uri(path):
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    mime = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png",
            "gif": "image/gif", "webp": "image/webp", "mp4": "video/mp4"}.get(ext)
    if not mime:
        raise SystemExit(f"unsupported media type: {path}")
    with open(path, "rb") as f:
        return f"data:{mime};base64," + base64.b64encode(f.read()).decode()


def linkify(text):
    return re.sub(
        r"https?://[^\s]+",
        lambda m: f'<a href="{html.escape(m.group(0))}" target="_blank" rel="noopener">{html.escape(m.group(0))}</a>',
        text,
    )


def fmt_time(ms, tz):
    if not ms:
        return ""
    d = dt.datetime.fromtimestamp(ms / 1000, tz=tz)
    return d.strftime("%Y-%m-%d %H:%M")


def render_html(payload, title, assets_dir):
    posts = payload["posts"]
    n = len(posts)
    utc = dt.timezone.utc
    bj = dt.timezone(dt.timedelta(hours=8))
    started = payload.get("started_ms")
    ended = payload.get("ended_ms")
    when = " · ".join(x for x in [fmt_time(started, utc) or None, fmt_time(ended, utc) or None] if x)
    if ended and started and ended - started <= 90 * 1000:
        when = fmt_time(started, utc)
    beijing = fmt_time(started, bj)
    author = payload.get("author") or "SemiAnalysis_"
    src = payload.get("source_url", "")

    meta = (f'Posted by @{html.escape(author)} · {when} UTC'
            + (f' ({beijing} Beijing)' if beijing else "")
            + f' · {n} posts merged<br>'
            + f'Source thread: <a href="{html.escape(src)}" target="_blank" rel="noopener">{html.escape(src)}</a>')

    blocks = []
    for p in posts:
        body = linkify(html.escape(p.get("text") or "")).replace("\n", "<br/>\n")
        media = ""
        for m in p.get("media", []):
            fn = m.get("file")
            if not fn:
                continue
            path = os.path.join(assets_dir, fn)
            if not os.path.exists(path):
                continue
            uri = data_uri(path)
            if m["kind"] == "photo":
                media += (f'<figure class="media"><img src="{uri}" '
                          f'alt="Image attached to this part" loading="lazy"/></figure>')
            else:
                poster = ""
                pfn = m.get("poster_file")
                if pfn and os.path.exists(os.path.join(assets_dir, pfn)):
                    poster = f' poster="{data_uri(os.path.join(assets_dir, pfn))}"'
                media += (f'<figure class="media"><video controls preload="metadata"{poster}>'
                          f'<source src="{uri}" type="video/mp4"/></video></figure>')
        blocks.append(f'<div class="part"><div class="text">{body}</div>{media}</div>')

    return f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{html.escape(title)}</title>
<style>
  :root{{--border:#e7e9ea;--text:#0f1419;--sub:#536471;--link:#1d9bf0;}}
  *{{box-sizing:border-box;}}
  html,body{{margin:0;padding:0;background:#fff;color:var(--text);
    font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
    -webkit-print-color-adjust:exact;print-color-adjust:exact;}}
  body{{padding:28px 18px 48px;}}
  .wrap{{max-width:640px;margin:0 auto;}}
  header.page{{margin:0 0 22px;}}
  h1{{font-size:22px;line-height:1.3;margin:0 0 8px;}}
  .meta{{color:var(--sub);font-size:14px;line-height:1.6;margin:0;}}
  .meta a{{color:var(--link);text-decoration:none;}}
  .part{{padding:14px 0;break-inside:avoid;}}
  .text{{font-size:17px;line-height:1.5;overflow-wrap:anywhere;}}
  .text a{{color:var(--link);text-decoration:none;word-break:break-all;}}
  figure.media{{margin:12px 0 2px;}}
  figure.media img{{width:100%;height:auto;border-radius:14px;border:1px solid var(--border);display:block;}}
  figure.media video{{width:100%;border-radius:14px;border:1px solid var(--border);background:#000;display:block;}}
  footer.page{{margin-top:26px;padding-top:16px;border-top:1px solid var(--border);color:var(--sub);font-size:13px;line-height:1.6;}}
  @media print{{body{{padding:0;}}a{{color:#0f1419;}}}}
</style>
</head>
<body>
<div class="wrap">
  <header class="page">
    <h1>{html.escape(title)}</h1>
    <p class="meta">{meta}</p>
  </header>
  {''.join(blocks)}
  <footer class="page">Compiled from the public X/Twitter thread on {dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d')}. All long-form post text and original image/video attachments are included in their original order.</footer>
</div>
</body>
</html>'''


def chrome_args_base(chrome, tmpdir):
    return [chrome, "--headless=new", "--disable-gpu", "--no-sandbox",
            "--disable-dev-shm-usage", f"--user-data-dir={tmpdir}"]


def measure_height(html_path, chrome, tmpdir):
    """Return document scrollHeight by injecting a title-writing probe."""
    with open(html_path, encoding="utf-8") as f:
        doc = f.read()
    probe = ('<script>window.addEventListener("load",function(){'
             'document.title="DSH_HEIGHT="+document.documentElement.scrollHeight;});</script>')
    tmp_html = html_path + ".measure.html"
    with open(tmp_html, "w", encoding="utf-8") as f:
        f.write(doc.replace("</body>", probe + "</body>"))
    args = chrome_args_base(chrome, tmpdir) + [
        "--virtual-time-budget=25000", "--dump-dom", "file://" + os.path.abspath(tmp_html)]
    try:
        r = subprocess.run(args, capture_output=True, timeout=120)
    finally:
        try:
            os.remove(tmp_html)
        except OSError:
            pass
    m = re.search(r"DSH_HEIGHT=(\d+)", r.stdout.decode("utf-8", "ignore"))
    return int(m.group(1)) if m else None


def screenshot(html_path, png_path, width, height, chrome, tmpdir):
    args = chrome_args_base(chrome, tmpdir) + [
        "--hide-scrollbars", f"--window-size={width},{int(height)}",
        f"--screenshot={os.path.abspath(png_path)}", "file://" + os.path.abspath(html_path)]
    subprocess.run(args, capture_output=True, timeout=180)
    return os.path.exists(png_path) and os.path.getsize(png_path) > 0


def render_pdf(html_path, pdf_path, chrome, tmpdir):
    args = chrome_args_base(chrome, tmpdir) + [
        "--no-pdf-header-footer", f"--print-to-pdf={os.path.abspath(pdf_path)}",
        "file://" + os.path.abspath(html_path)]
    subprocess.run(args, capture_output=True, timeout=180)
    return os.path.exists(pdf_path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--thread", required=True, help="directory containing thread.json")
    ap.add_argument("--title", default=None)
    ap.add_argument("--filename", default=None, help="output basename (default x-thread-report)")
    ap.add_argument("--html", action="store_true", help="also save the intermediate HTML")
    ap.add_argument("--pdf", action="store_true", help="also render a PDF")
    ap.add_argument("--no-png", dest="png", action="store_false", help="skip the PNG screenshot")
    ap.add_argument("--png", dest="png", action="store_true", default=True)
    ap.add_argument("--width", type=int, default=900, help="PNG width in pixels")
    ap.add_argument("--chrome", default=None)
    args = ap.parse_args()

    thread_dir = os.path.abspath(args.thread)
    with open(os.path.join(thread_dir, "thread.json"), encoding="utf-8") as f:
        payload = json.load(f)

    title = args.title
    if not title:
        first = (payload["posts"][0].get("text") or "").split("\n")[0]
        title = first[:80] + ("…" if len(first) > 80 else "")
        title = f"{payload.get('author', 'X')} thread: {title}"

    stem = args.filename or "x-thread-report"
    if stem.lower().endswith((".html", ".png", ".pdf")):
        stem = os.path.splitext(stem)[0]

    assets = os.path.join(thread_dir, "assets")
    doc = render_html(payload, title, assets)

    chrome = find_chrome(args.chrome)
    tmpdir = tempfile.mkdtemp(prefix="xthread-build-")
    try:
        # The HTML is an intermediate artifact; keep it only when asked.
        if args.html:
            out_html = os.path.join(thread_dir, stem + ".html")
        else:
            out_html = os.path.join(tmpdir, stem + ".html")
        with open(out_html, "w", encoding="utf-8") as f:
            f.write(doc)
        log(f"rendered intermediate HTML ({len(doc)} bytes)")

        if args.png:
            height = measure_height(out_html, chrome, tmpdir)
            if not height:
                log("warning: could not measure page height; using 2000")
                height = 2000
            height = max(600, min(int(height) + 2, 20000))
            out_png = os.path.join(thread_dir, stem + ".png")
            if screenshot(out_html, out_png, args.width, height, chrome, tmpdir):
                log(f"wrote {out_png} ({os.path.getsize(out_png)} bytes, {args.width}x{height})")
            else:
                log("png screenshot failed")

        if args.pdf:
            out_pdf = os.path.join(thread_dir, stem + ".pdf")
            if render_pdf(out_html, out_pdf, chrome, tmpdir):
                log(f"wrote {out_pdf} ({os.path.getsize(out_pdf)} bytes)")
            else:
                log("pdf render failed")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
build_report.py — turn fetch_thread.py output into one merged HTML report (+PDF).

Usage:
    python3 build_report.py --thread DIR [--title TITLE] [--filename NAME.html]
                            [--pdf|--no-pdf] [--chrome PATH] [--proxy URL]

The report has a single header and footer; all post texts are concatenated in
their original order with image/video attachments kept at their positions.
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


def render_pdf(html_path, pdf_path, chrome, proxy=None):
    args = [chrome, "--headless=new", "--disable-gpu", "--no-sandbox",
            "--disable-dev-shm-usage", "--no-pdf-header-footer",
            f"--print-to-pdf={pdf_path}", "file://" + os.path.abspath(html_path)]
    tmp = tempfile.mkdtemp(prefix="xthread-pdf-")
    try:
        args.insert(5, f"--user-data-dir={tmp}")
        r = subprocess.run(args, capture_output=True, timeout=180)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if r.returncode != 0 and not os.path.exists(pdf_path):
        log(f"pdf render failed: {r.stderr[-300:]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--thread", required=True, help="directory containing thread.json")
    ap.add_argument("--title", default=None)
    ap.add_argument("--filename", default=None)
    ap.add_argument("--pdf", dest="pdf", action="store_true", default=True)
    ap.add_argument("--no-pdf", dest="pdf", action="store_false")
    ap.add_argument("--chrome", default=None)
    ap.add_argument("--proxy", default=os.environ.get("DSH_X_PROXY", "http://127.0.0.1:7897"))
    args = ap.parse_args()

    thread_dir = os.path.abspath(args.thread)
    with open(os.path.join(thread_dir, "thread.json"), encoding="utf-8") as f:
        payload = json.load(f)

    title = args.title
    if not title:
        first = (payload["posts"][0].get("text") or "").split("\n")[0]
        title = first[:80] + ("…" if len(first) > 80 else "")
        title = f"{payload.get('author', 'X')} thread: {title}"

    assets = os.path.join(thread_dir, "assets")
    doc = render_html(payload, title, assets)

    filename = args.filename or "x-thread-report.html"
    if not filename.lower().endswith(".html"):
        filename += ".html"
    out_html = os.path.join(thread_dir, filename)
    with open(out_html, "w", encoding="utf-8") as f:
        f.write(doc)
    log(f"wrote {out_html} ({len(doc)} bytes)")

    if args.pdf:
        chrome = find_chrome(args.chrome)
        out_pdf = os.path.splitext(out_html)[0] + ".pdf"
        render_pdf(out_html, out_pdf, chrome, args.proxy)
        if os.path.exists(out_pdf):
            log(f"wrote {out_pdf} ({os.path.getsize(out_pdf)} bytes)")
        else:
            log("pdf was not produced")


if __name__ == "__main__":
    main()

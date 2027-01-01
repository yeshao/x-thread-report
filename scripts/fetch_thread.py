#!/usr/bin/env python3
"""
fetch_thread.py — fetch one X/Twitter thread (root post + author reply parts).

Usage:
    python3 fetch_thread.py <status-url-or-id> [-o OUTDIR] [--proxy URL] [--chrome PATH]

Outputs:
    OUTDIR/thread.json      structured posts (text, media, timestamps, links)
    OUTDIR/assets/*         downloaded original images / videos

Requirements on this machine:
  * a working HTTP proxy (default http://127.0.0.1:7897) for x.com and pbs.twimg.com
  * Google Chrome (used headless to render the thread and discover reply ids)
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse

DEFAULT_PROXY = os.environ.get("DSH_X_PROXY", "http://127.0.0.1:7897")

CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
]

# No credentials live in this bundle. The public x.com web-client bearer token
# is discovered at runtime from the logged-out entry bundle (and cached in the
# system temp directory); set DSH_X_BEARER to override.
BEARER_CACHE = os.path.join(tempfile.gettempdir(), "x-thread-report-bearer")

GQL_TWEET_RESULT_BY_REST_ID = "pyHCkM-yACMjHTdPLXruSQ"

RELAY_VARS = {
    "__relay_internal__pv__xclientsfeaturesappviewerisloggedinrelayprovider": False,
    "__relay_internal__pv__replydownvoteenabledrelayprovider": False,
    "__relay_internal__pv__xclientsfeaturestweetcomponentspostctapostctafetchenabledrelayprovider": False,
    "__relay_internal__pv__xclientsfeaturestweetcomponentsgrokanalyzepostrelayprovider": False,
    "__relay_internal__pv__xclientsfeaturestranslationgroktranslatedpostenabledrelayprovider": False,
    "__relay_internal__pv__xclientsfeaturestranslationnoteautotranslationenabledrelayprovider": False,
    "__relay_internal__pv__liveeventpostcontextenabledrelayprovider": False,
    "__relay_internal__pv__xclientsfeaturestweetsportspostcontextenabledrelayprovider": False,
    "__relay_internal__pv__timelineuserbioautotranslationrelayprovider": False,
}

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")


def log(msg):
    print(f"[fetch_thread] {msg}", file=sys.stderr)


def find_chrome(explicit=None):
    if explicit:
        if not os.path.exists(explicit):
            raise SystemExit(f"chrome not found: {explicit}")
        return explicit
    for c in CHROME_CANDIDATES:
        if os.path.exists(c):
            return c
    found = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chrome")
    if found:
        return found
    raise SystemExit("Google Chrome not found; pass --chrome /path/to/chrome")


def curl(args, proxy, timeout=40):
    cmd = ["curl", "-sS", "-m", str(timeout), "-x", proxy] + args
    r = subprocess.run(cmd, capture_output=True, timeout=timeout + 10)
    return r.returncode, r.stdout


def extract_status_id(arg):
    m = re.search(r"/status/(\d+)", arg)
    if m:
        return m.group(1)
    if re.fullmatch(r"\d{15,20}", arg):
        return arg
    raise SystemExit(f"cannot parse status id from: {arg}")


def status_url(author, tid):
    return f"https://x.com/{author}/status/{tid}"


def render_status_page(chrome, proxy, url):
    """Render the status page in headless Chrome and return the DOM text."""
    tmp = tempfile.mkdtemp(prefix="xthread-render-")
    args = [
        chrome, "--headless=new", "--disable-gpu", "--no-sandbox",
        "--disable-dev-shm-usage", f"--proxy-server={proxy}",
        f"--user-data-dir={tmp}", "--disable-blink-features=AutomationControlled",
        f"--user-agent={UA}", "--window-size=1280,900",
        "--virtual-time-budget=35000", "--dump-dom", url,
    ]
    try:
        r = subprocess.run(args, capture_output=True, timeout=120)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    dom = r.stdout.decode("utf-8", "ignore")
    if len(dom) < 2000:
        log(f"warning: rendered page looks small ({len(dom)} bytes)")
    return dom


def discover_candidate_ids(dom, root_id):
    ids = []
    for m in re.finditer(r"/[A-Za-z0-9_]+/status/(\d+)", dom):
        tid = m.group(1)
        if tid != root_id and tid not in ids:
            ids.append(tid)
    return ids


def download_text(url, proxy, timeout=60):
    code, body = curl(["-A", UA, url], proxy, timeout)
    if code != 0:
        return None
    return body.decode("utf-8", "ignore")


def resolve_bearer(proxy):
    """Return the public x.com web-client bearer token without storing it here."""
    env = os.environ.get("DSH_X_BEARER", "").strip()
    if env:
        return env
    try:
        with open(BEARER_CACHE, encoding="utf-8") as f:
            cached = f.read().strip()
        if cached.startswith("AAAAAAAAAAAA"):
            return cached
    except OSError:
        pass

    log("discovering x.com web-client bearer token from the logged-out bundle...")
    page = download_text("https://x.com/", proxy)
    m = re.search(r"https://abs\.twimg\.com/x-web/x-web/entry-client-logged-out-[A-Za-z0-9_\-]+\.js", page or "")
    if not m:
        raise SystemExit("could not locate the x.com entry bundle; set DSH_X_BEARER")
    entry = download_text(m.group(0), proxy)
    names = sorted(set(re.findall(r"\./assets/([A-Za-z0-9_\-]+)\.js", entry or "")))
    for name in names[:60]:
        js = download_text(f"https://abs.twimg.com/x-web/x-web/assets/{name}.js", proxy)
        hit = re.search(r"(AAAAAAAAAAAA[A-Za-z0-9%._\-]{30,})", js or "")
        if hit:
            token = hit.group(1)
            try:
                os.makedirs(os.path.dirname(BEARER_CACHE), exist_ok=True)
                with open(BEARER_CACHE, "w", encoding="utf-8") as f:
                    f.write(token)
                os.chmod(BEARER_CACHE, 0o600)
            except OSError:
                pass
            log("bearer token discovered and cached outside this repo")
            return token
    raise SystemExit("bearer token discovery failed; set DSH_X_BEARER to override")


def get_guest_token(proxy, bearer):
    code, body = curl(
        ["-X", "POST", "-H", f"Authorization: Bearer {bearer}",
         "-H", f"User-Agent: {UA}",
         "https://api.twitter.com/1.1/guest/activate.json"],
        proxy,
    )
    data = json.loads(body.decode("utf-8", "ignore"))
    return data["guest_token"]


def gql_call(opid, name, variables, proxy, bearer, guest):
    v = dict(variables)
    v.setdefault("withFocalTweet", False)
    for k, val in RELAY_VARS.items():
        v.setdefault(k, val)
    q = urllib.parse.urlencode({"variables": json.dumps(v), "features": "{}"})
    url = f"https://x.com/i/api/graphql/{opid}/{name}?{q}"
    code, body = curl(["-H", f"Authorization: Bearer {bearer}",
                       "-H", f"x-guest-token: {guest}",
                       "-H", f"User-Agent: {UA}", url], proxy)
    if code != 0:
        raise RuntimeError(f"graphql request failed (curl {code})")
    return json.loads(body.decode("utf-8", "ignore"))


def fetch_tweet(tid, proxy, bearer, guest):
    d = gql_call(GQL_TWEET_RESULT_BY_REST_ID, "TweetResultByRestId",
                 {"restId": tid}, proxy, bearer, guest)
    res = (((d.get("data") or {}).get("tweet_result_by_rest_id") or {}).get("result"))
    if not res:
        raise RuntimeError(f"tweet {tid} not available: {json.dumps(d)[:300]}")
    core = ((res.get("core") or {}).get("user_results") or {}).get("result") or {}
    author = ((core.get("core") or {}).get("screen_name")) or ""
    nt = (res.get("note_tweet") or {})
    note = (nt.get("note_tweet_results") or {}).get("result") or {}
    text = note.get("text") or (res.get("details") or {}).get("full_text") or ""
    reply_to = (res.get("reply_to_results") or {}).get("rest_id")
    created_ms = (res.get("details") or {}).get("created_at_ms")
    media = []
    for m in res.get("media_entities2") or []:
        kind = m.get("type")
        if kind == "photo":
            url = m.get("media_url_https") or m.get("media_url")
            if url:
                media.append({"kind": "photo", "url": url})
        elif kind in ("video", "gif"):
            variants = (((m.get("video_info") or {}).get("variants")) or [])
            mp4 = [x for x in variants if x.get("content_type") == "video/mp4"]
            mp4.sort(key=lambda x: x.get("bitrate") or 0, reverse=True)
            if mp4:
                poster = m.get("media_url_https") or m.get("media_url")
                media.append({"kind": "video", "url": mp4[0].get("url"), "poster": poster})
    return {
        "id": tid,
        "author": author,
        "text": text,
        "reply_to": reply_to,
        "created_ms": created_ms,
        "media": media,
        "url": status_url(author, tid),
    }


def extract_final_frame(video_path, out_path, ffmpeg=None):
    """Extract the last frame of a video with ffmpeg.

    X's ``media_url_https`` poster is frame 0, so animated chart videos show
    their initial state (e.g. "$0.0B") in the report. The final frame is the
    fully rendered chart. Returns True when a frame was written.
    """
    exe = ffmpeg or shutil.which("ffmpeg")
    if not exe:
        return False
    try:
        proc = subprocess.run(
            [exe, "-v", "error", "-sseof", "-0.1", "-i", video_path,
             "-frames:v", "1", "-q:v", "2", out_path, "-y"],
            capture_output=True, timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return proc.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 1000


def download_media(post, assets_dir, proxy):
    for idx, m in enumerate(post["media"], 1):
        if m["kind"] == "photo":
            base = m["url"].split("?", 1)[0]
            fmt = "png" if os.path.splitext(base)[1].lower() == ".png" else "jpg"
            src = base + f"?format={fmt}&name=orig"
            ext = fmt
        else:
            src = m["url"]
            ext = "mp4"
        fn = f"{post['id']}_{idx}.{ext}"
        path = os.path.join(assets_dir, fn)
        code, body = curl(["-A", UA, "-o", path, src], proxy, timeout=90)
        if code != 0 or not os.path.exists(path) or os.path.getsize(path) < 1000:
            log(f"warning: media download failed for {src}")
            continue
        m["file"] = os.path.basename(path)
        if m["kind"] == "video":
            final = os.path.join(assets_dir, f"{post['id']}_{idx}_final.jpg")
            if extract_final_frame(path, final):
                m["poster_file"] = os.path.basename(final)
            elif m.get("poster"):
                pbase = m["poster"].split("?", 1)[0]
                pfmt = "png" if os.path.splitext(pbase)[1].lower() == ".png" else "jpg"
                psrc = pbase + f"?format={pfmt}&name=orig"
                ppath = os.path.join(assets_dir, f"{post['id']}_{idx}_poster.{pfmt}")
                curl(["-A", UA, "-o", ppath, psrc], proxy, timeout=90)
                if os.path.exists(ppath) and os.path.getsize(ppath) > 1000:
                    m["poster_file"] = os.path.basename(ppath)


def build_chain(root, posts_by_id):
    """Order candidates into the reply chain that starts at ``root``.

    The status page exposes far more posts by the same author than the thread
    itself: "More from this author", quoted tweets, older standalone posts.
    Only a post that answers the post we are currently at belongs in the
    chain, so everything else is skipped and logged. Appending those would
    present an unrelated -- often older -- tweet as part of the thread.
    """
    children = {}
    for t in posts_by_id.values():
        if t["reply_to"]:
            children.setdefault(t["reply_to"], []).append(t)
    for v in children.values():
        v.sort(key=lambda x: (x.get("created_ms") or 0, x["id"]))

    chain = [root]
    seen = {root["id"]}
    cur = root
    while True:
        nxt = [
            c
            for c in children.get(cur["id"], [])
            if c["id"] not in seen
            and (c.get("created_ms") or 0) >= (cur.get("created_ms") or 0)
        ]
        if not nxt:
            break
        if len(nxt) > 1:
            log(f"note: {cur['id']} has {len(nxt)} replies by this author; following {nxt[0]['id']}")
        cur = nxt[0]
        seen.add(cur["id"])
        chain.append(cur)

    # Continue the chain with anything else that answers its current tail.
    for t in sorted(
        (t for t in posts_by_id.values() if t["id"] not in seen),
        key=lambda x: (x.get("created_ms") or 0, x["id"]),
    ):
        if t["reply_to"] != cur["id"]:
            log(f"skip {t['id']}: not a reply to {cur['id']} (reply_to={t['reply_to']})")
            continue
        if (t.get("created_ms") or 0) < (cur.get("created_ms") or 0):
            log(f"skip {t['id']}: written before its parent {cur['id']}")
            continue
        log(f"attaching reply {t['id']} (reply_to={t['reply_to']})")
        cur = t
        seen.add(t["id"])
        chain.append(t)

    return chain


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target", help="status URL or numeric tweet id")
    ap.add_argument("-o", "--out", default=".")
    ap.add_argument("--proxy", default=DEFAULT_PROXY)
    ap.add_argument("--chrome", default=None)
    ap.add_argument("--ids", nargs="*", default=None,
                    help="optional explicit part ids; skips DOM discovery")
    args = ap.parse_args()

    root_id = extract_status_id(args.target)
    outdir = os.path.abspath(args.out)
    assets = os.path.join(outdir, "assets")
    os.makedirs(assets, exist_ok=True)

    chrome = find_chrome(args.chrome)
    bearer = resolve_bearer(args.proxy)
    guest = get_guest_token(args.proxy, bearer)
    log(f"guest token acquired; root post {root_id}")

    root = fetch_tweet(root_id, args.proxy, bearer, guest)
    log(f"root post author @{root['author']}, {len(root['text'])} chars, {len(root['media'])} media")

    if args.ids:
        candidate_ids = [i for i in args.ids if i != root_id]
    else:
        url = status_url(root["author"], root_id)
        dom = render_status_page(chrome, args.proxy, url)
        candidate_ids = discover_candidate_ids(dom, root_id)
        log(f"discovered {len(candidate_ids)} candidate reply ids from page")

    posts_by_id = {root_id: root}
    for tid in candidate_ids:
        try:
            t = fetch_tweet(tid, args.proxy, bearer, guest)
        except Exception as e:
            log(f"skip candidate {tid}: {e}")
            continue
        if t["author"] != root["author"]:
            log(f"skip candidate {tid}: author @{t['author']} != @{root['author']}")
            continue
        posts_by_id[tid] = t

    chain = build_chain(root, posts_by_id)

    for i, p in enumerate(chain, 1):
        download_media(p, assets, args.proxy)
        log(f"part {i}/{len(chain)}: {p['id']} {len(p['text'])} chars, {len(p['media'])} media")

    created = [p["created_ms"] for p in chain if p.get("created_ms")]
    payload = {
        "root_id": root_id,
        "author": root["author"],
        "started_ms": min(created) if created else None,
        "ended_ms": max(created) if created else None,
        "source_url": status_url(root["author"], root_id),
        "count": len(chain),
        "posts": chain,
    }
    path = os.path.join(outdir, "thread.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    log(f"wrote {path} ({len(chain)} parts)")


if __name__ == "__main__":
    main()

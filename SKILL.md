---
name: x-thread-report
description: "Fetch an X/Twitter thread (root post plus the author's reply parts) and compile it into a single merged HTML/PNG report that keeps the original post order and images."
whenToUse: "When the user shares an X or Twitter status URL and wants the whole thread — including the author's follow-up replies — collected and compiled into one readable report or document."
---

# X thread → merged report

Use this skill when given an `x.com` / `twitter.com` `/status/<id>` link and asked to collect the full thread, especially when the thread continues in the author's own replies. The output is one merged document with a single header and footer: all posts in original order, long-form text untruncated, image/video attachments kept at their positions, and no per-post headers or divider lines unless the user asks for them.

## Requirements on the machine

- A reachable HTTP proxy for `x.com`, `api.twitter.com` and `pbs.twimg.com`. Default is `http://127.0.0.1:7897`; override with `--proxy` or `$DSH_X_PROXY`.
- Google Chrome (headless) for rendering the status page, the full-page PNG screenshot, and optional PDF printing.
- `curl`, `python3`.

## Workflow

Run both scripts from the skill's `scripts/` directory (they are plain Python, no dependencies).

1. Fetch the thread data:

   ```sh
   python3 scripts/fetch_thread.py "<status-url-or-id>" -o <output-dir>
   ```

   This renders the status page in headless Chrome, discovers reply ids, keeps only posts by the same author, reconstructs the reply chain starting at the root post, downloads every image/video into `<output-dir>/assets/`, and writes `<output-dir>/thread.json`.

2. Build the merged report:

   ```sh
   python3 scripts/build_report.py --thread <output-dir> \
       --title "Thread title" --filename my-thread.html
   ```

   Produces the self-contained HTML (media embedded as data URIs) and, by default, a full-length PNG screenshot of that page (`<name>.png`). Pass `--pdf` to also render a PDF, or `--no-png` to skip the screenshot.

Then present the HTML/PNG to the user. Keep the report content faithful: preserve original wording, typos, links and post order; do not editorialize.

## Where the pieces come from

- Reply ids are discovered by rendering the status page (`--dump-dom`) because the conversation API is gated; the reply chain is rebuilt from each post's `reply_to_results`.
- Full untruncated text comes from the tweet's `note_tweet.note_tweet_results.result.text`; fall back to `details.full_text` for short posts.
- Images/videos come from `media_entities2`; photos are downloaded at original resolution from `pbs.twimg.com/media/<id>?format=jpg&name=orig`.

## Known fragility

- The web-client bearer token in `fetch_thread.py` rotates when Twitter ships a new web build. If GraphQL calls start failing with 404/401, re-extract the `AAAAAAAA…` token from the logged-out entry bundle on `abs.twimg.com` and update the constant.
- The reply-discovery page render can fail if X shows a bot interstitial; retry once, then pass the part ids explicitly with `--ids <id1> <id2> …`.
- If the proxy is down, nothing here can reach X; say so instead of inventing content.

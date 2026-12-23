---
name: x-thread-report
description: "Fetch an X/Twitter thread (root post plus the author's reply parts) and compile it into a single merged PNG report that keeps the original post order and images."
whenToUse: "When the user shares an X or Twitter status URL and wants the whole thread — including the author's follow-up replies — collected and compiled into one readable report or document."
---

# X thread → merged report

Use this skill when given an `x.com` / `twitter.com` `/status/<id>` link and asked to collect the full thread, especially when the thread continues in the author's own replies. The output is one merged image with a single header and footer: all posts in original order, long-form text untruncated, image/video attachments kept at their positions, and no per-post headers or divider lines unless the user asks for them.

## Requirements on the machine

- A reachable HTTP proxy for `x.com`, `api.twitter.com` and `pbs.twimg.com`. Default is `http://127.0.0.1:7897`; override with `--proxy` or `$DSH_X_PROXY`.
- Google Chrome (headless) for rendering the status page, the full-page PNG screenshot, and optional PDF printing.
- `curl`, `python3`.
- `ffmpeg` (optional) to extract a video's final frame for the poster; without it the report falls back to X's frame-0 thumbnail.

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
       --title "Thread title" --filename my-thread
   ```

   Produces a full-length PNG (`<name>.png`). The HTML used for rendering is kept only when `--html` is passed; add `--pdf` for a PDF, or `--no-png` to skip the image.

Then present the PNG to the user. Keep the report content faithful: preserve original wording, typos, links and post order; do not editorialize.

## Where the pieces come from

- Reply ids are discovered by rendering the status page (`--dump-dom`) because the conversation API is gated; the reply chain is rebuilt from each post's `reply_to_results`.
- Full untruncated text comes from the tweet's `note_tweet.note_tweet_results.result.text`; fall back to `details.full_text` for short posts.
- Images/videos come from `media_entities2`; photos are downloaded at original resolution from `pbs.twimg.com/media/<id>?format=jpg&name=orig`.
- Video posters use the last frame (extracted with `ffmpeg -sseof -0.1`), because X's `media_url_https` thumbnail is frame 0 and animated chart videos would otherwise render as their initial state (e.g. `$0.0B`). If ffmpeg is missing or extraction fails, the API thumbnail is used.

## Known fragility

- No credentials are stored in this bundle: the public x.com web-client bearer token is discovered at runtime from the logged-out entry bundle and cached in the system temp directory. If discovery fails, set `DSH_X_BEARER` to the current token.
- The reply-discovery page render can fail if X shows a bot interstitial; retry once, then pass the part ids explicitly with `--ids <id1> <id2> …`.
- If the proxy is down, nothing here can reach X; say so instead of inventing content.

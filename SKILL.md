---
name: x-thread-report
description: "Fetch an X/Twitter status or thread and produce a merged report, a vertically stitched image of all photos, or both — auto-detecting the mode from the request."
whenToUse: "When the user shares an X/Twitter status link and wants its content collected into one output: a full report with text and images, a single tall image stitching all photos, or a hybrid of both."
---

# X thread → report / stitch / hybrid

Use this skill when given an `x.com` / `twitter.com` `/status/<id>` link and asked to collect, merge or compile it. The thread is fetched once, then rendered in the requested mode:

| Mode | Output |
| --- | --- |
| `report` | One long PNG (optional PDF) with the full untruncated text and every image/video attachment at its original position; no per-post headers unless asked. |
| `stitch` | One tall PNG containing only the photos, concatenated vertically in post/media order, no captions or dividers. |
| `hybrid` | Both files in the same directory: `<id>-stitched.png` + `<id>-report.png` (and `.pdf`/`.html` if requested). |

## Requirements on the machine

- A reachable HTTP proxy for `x.com`, `api.twitter.com` and `pbs.twimg.com`. Default is `http://127.0.0.1:7897`; override with `--proxy` or `$DSH_X_PROXY`.
- Google Chrome (headless) for reply discovery and report rendering.
- `curl`, `python3`; Pillow for stitching (the script re-executes itself with a Pillow-enabled interpreter, e.g. `$DSH_PYTHON`, when needed).
- `ffmpeg` (optional) to extract a video's final frame for the report poster; without it the report falls back to X's frame-0 thumbnail.

## Workflow

Run the unified entry point from the skill's `scripts/` directory:

```sh
python3 scripts/run_thread.py "<status-url-or-id>" \
    --intent "<the user's original request wording>" [-o <output-dir>]
```

Pass the user's wording verbatim in `--intent`: with the default `--mode auto` the script detects whether they want a report, a stitched image, or both. Explicit `--mode report|stitch|hybrid` overrides detection.

Outputs land in `-o <output-dir>`, or `./xthread_<root-id>` when omitted. The command prints the absolute path(s) of everything it produced; present those files to the user.

### Detection rules (auto mode)

- Hybrid wording (`hybrid`, `混合`, `both modes`, `报告和拼接`, …) → `hybrid`.
- Otherwise keyword scoring on `--intent`:
  - stitch words: `拼接`, `串行`, `竖向拼`, `合并成一张`, `拼成一张`, `长图`, `stitch`, `concat`, `stack`, `merge the images`, `into one image`, …
  - report words: `报告`, `汇总`, `完整`, `摘要`, `存档`, `report`, `summary`, `digest`, `full thread`, `pdf`, …
  - both kinds present → `hybrid`; one kind → that mode; none → defaults to `report`.

If no `--intent` is available, choose the mode yourself from the conversation context and pass it explicitly.

### Useful options

| Option | Effect |
| --- | --- |
| `--mode report\|stitch\|hybrid` | Force a mode instead of auto-detection. |
| `--pdf` | Also render a PDF (report/hybrid). |
| `--html` | Keep the intermediate HTML used for the report. |
| `--report-width N` | Report PNG width in pixels (default 900). |
| `--stitch-mode width\|none` | `width` scales every photo to the widest one (default); `none` keeps native sizes. |
| `--gap N` | Vertical gap between photos in the stitch (default 0). |
| `--background COLOR` | Stitch canvas background (default `#ffffff`). |
| `--video-poster` | Append video poster frames to the stitch; videos are never embedded. |
| `--filename-base NAME` | Basename for outputs (default: the root tweet id). |
| `--skip-fetch` | Re-render from an existing `<outdir>/thread.json` without touching X. |

The individual steps can also be run on their own:

```sh
python3 scripts/fetch_thread.py "<status-url-or-id>" -o <output-dir>
python3 scripts/build_report.py --thread <output-dir> [--pdf] [--html]
python3 scripts/stitch_images.py --thread <output-dir>
```

## Where the pieces come from

- Reply ids are discovered by rendering the status page (`--dump-dom`) because the conversation API is gated; the reply chain is rebuilt from each post's `reply_to_results` and restricted to the author's own posts.
- Full untruncated text comes from `note_tweet.note_tweet_results.result.text`; falls back to `details.full_text` for short posts.
- Photos are downloaded at original resolution from `pbs.twimg.com`, choosing `?format=png` or `?format=jpg` from the URL extension (with fallbacks), so PNG-only threads work.
- Video attachments are saved as MP4; with `ffmpeg` the report poster is the video's final frame, otherwise X's frame-0 thumbnail.

## Known fragility

- No credentials are stored in this bundle: the public x.com web-client bearer token is discovered at runtime from the logged-out entry bundle and cached in the system temp directory. If discovery fails, set `DSH_X_BEARER` to the current token.
- The reply-discovery page render can fail if X shows a bot interstitial; retry once, then pass the part ids explicitly to `fetch_thread.py --ids <id1> <id2> …`.
- If the proxy is down, nothing here can reach X; say so instead of inventing content.

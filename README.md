# x-thread-report

A DeepSeek Harness skill bundle that fetches an X/Twitter thread (root post plus the author's reply parts) and renders it in one of three modes:

- **report** — one merged full-length **PNG** (optional PDF) with the full untruncated text and every image/video attachment at its original position, keeping the original order.
- **stitch** — one tall **PNG** containing only the photos, concatenated vertically in post/media order, no captions or dividers.
- **hybrid** — both files in the same output directory.

`run_thread.py` fetches once, auto-detects the mode from the request wording (`--intent`), and dispatches to `fetch_thread.py`, `build_report.py` and `stitch_images.py`.

## Install

Copy this directory into your user skill root:

```sh
mkdir -p ~/.dsh/skills
cp -R x-thread-report ~/.dsh/skills/
```

It appears in the session skill catalog automatically (`@deepseek-ai/dsh-skill-filesystem` watches the directory).

## Usage

```sh
cd ~/.dsh/skills/x-thread-report
python3 scripts/run_thread.py "<status-url-or-id>" --intent "<your request>" [-o <output-dir>]
```

Examples:

```sh
# auto: report / stitch / hybrid is chosen from the wording
python3 scripts/run_thread.py "https://x.com/user/status/123" --intent "把这些图竖向拼接成一张"

# explicit modes
python3 scripts/run_thread.py "https://x.com/user/status/123" --mode stitch
python3 scripts/run_thread.py "https://x.com/user/status/123" --mode report --pdf
python3 scripts/run_thread.py "https://x.com/user/status/123" --mode hybrid
```

Outputs are written to `-o <output-dir>` (default `./xthread_<root-id>`): `<id>-stitched.png`, `<id>-report.png`, plus optional `.pdf`/`.html`.

Requirements: a reachable HTTP proxy for `x.com`/`pbs.twimg.com` (default `http://127.0.0.1:7897`), Google Chrome headless, `curl`, `python3`, Pillow (used by the stitch script). `ffmpeg` is optional and puts each video's final frame in the report poster (fallback: X's frame-0 thumbnail).

See [SKILL.md](SKILL.md) for the full workflow, mode-detection rules and known fragility.

## License

MIT — see [LICENSE](LICENSE).

# x-thread-report

A DeepSeek Harness skill bundle that fetches an X/Twitter thread (root post plus the author's reply parts) and compiles it into one merged full-length **PNG** report keeping the original order and media.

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
python3 scripts/fetch_thread.py "<status-url-or-id>" -o <output-dir>
python3 scripts/build_report.py --thread <output-dir> --title "Thread title"
```

This writes `<name>.png` (default `x-thread-report.png`). Options: `--html` also saves the intermediate HTML, `--pdf` adds a PDF, `--no-png` skips the image, `--width N` sets the image width (default 900).

Requirements: a reachable HTTP proxy for `x.com`/`pbs.twimg.com` (default `http://127.0.0.1:7897`), Google Chrome headless, `curl`, `python3`. `ffmpeg` is optional and used to put each video's final frame in the report poster (fallback: X's frame-0 thumbnail).

See [SKILL.md](SKILL.md) for the full workflow and known fragility.

## License

MIT — see [LICENSE](LICENSE).

# x-thread-report

A DeepSeek Harness skill bundle that fetches an X/Twitter thread (root post plus the author's reply parts) and compiles it into one merged HTML/PDF report keeping the original order and media.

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

Requirements: a reachable HTTP proxy for `x.com`/`pbs.twimg.com` (default `http://127.0.0.1:7897`), Google Chrome headless, `curl`, `python3`.

See [SKILL.md](SKILL.md) for the full workflow and known fragility.

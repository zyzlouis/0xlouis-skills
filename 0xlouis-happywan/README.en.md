# 0xlouis-happywan

[中文](README.md)

A HappyWan video-generation skill for coding agents (Claude Code, Codex, etc.). It calls Alibaba Cloud Model Studio (Bailian) official endpoints directly with your own key — no reseller, no markup, no key hosting.

> **Unofficial.** Not affiliated with Alibaba Cloud. The official docs are the source of truth for the API and pricing.

## Relation to the official `bl` CLI

Alibaba Cloud Model Studio already ships an official CLI, `bl` ([modelstudioai/cli](https://github.com/modelstudioai/cli)), covering text, image, video, speech, knowledge bases, app orchestration and more — HappyWan included. If you want the whole platform, use the official one.

This skill is a lighter, single-file alternative: HappyWan video generation only, one Python script using only the standard library (Python 3.9+), no Node required. Drop it into your skills folder and go.

## Features

- Five task types: text-to-video, image-to-video (first frame, last frame, first + last), reference-to-video (image / video / audio references), video edit, video extend
- **Quote before you spend**: without `--yes` it is a dry run — prints the request body and a cost estimate, never calls the API. The skill tells the agent to quote and wait for your OK
- **No double charges**: the task ID is saved to disk the moment it is returned; resume with `--resume`. A network failure during submission is never retried automatically
- **Ledger**: actual seconds and cost of every clip go to `~/.happywan/ledger.jsonl`. The ledger also stores the full prompt, local paths of reference files, and the directory the call was made from — on your machine only, never uploaded (see "For agent audits")
- Local images and audio are inlined as base64 data URIs; media combinations, duration and ratio are validated locally against the official rules

## Test status

| Task | Status |
|---|---|
| Text-to-video | ✅ Ran for real (subscription plan; 5 s 480P, 15 s 480P) |
| Reference-to-video | ✅ Ran for real (subscription plan; multiple local reference images; longest 45 s 720P with 12 reference images, took 56 min 46 s) |
| Image-to-video (first / last / first + last frame) | Not tested live. Request bodies match the official examples byte for byte |
| Video edit | Not tested live. Request body matches the official example |
| Video extend | Not tested live. Request body matches the official example |
| Pay-as-you-go channel | Not tested live (all live runs used the subscription plan) |

Measured wait times (subscription plan, submission to download):

| Clip | Time |
|---|---|
| 5 s 480P text-to-video | 3 min 19 s |
| 12–15 s 480P (text / reference) | 5 min 40 s – 7 min 08 s |
| 45 s 720P reference-to-video (12 reference images) | **56 min 46 s** |

Long clips can take close to an hour — see "Usage" for how to wait.

## Install

**Claude Code**: copy the whole `0xlouis-happywan/` folder into `~/.claude/skills/` and start a new session.

```bash
git clone https://github.com/zyzlouis/0xlouis-skills.git
cp -r 0xlouis-skills/0xlouis-happywan ~/.claude/skills/
```

**Other agents**: have the agent read `SKILL.md` and call `scripts/happywan.py` as it describes. (`SKILL.md` is written in Chinese; the script's messages are in Chinese too.)

Prerequisite: activate HappyWan in the Model Studio console (Happy-series models must be activated separately, per region).

## Credentials

Two official channels — pick one and set environment variables (e.g. in `~/.zshrc`). **Never paste keys into the chat.**

| | Subscription (Token Plan) | Pay-as-you-go |
|---|---|---|
| Env vars | `TOKEN_PLAN_API_KEY` (starts with `sk-sp-`) | `DASHSCOPE_API_KEY` + `HAPPYWAN_WORKSPACE_ID` |
| Endpoint | `token-plan.cn-beijing.maas.aliyuncs.com` (fixed) | `{workspace-id}.cn-beijing.maas.aliyuncs.com` (`HAPPYWAN_REGION` to change) |
| Billing | Plan quota | Per second |

If `TOKEN_PLAN_API_KEY` is set, the plan channel is the default; otherwise pay-as-you-go. Override with `--channel plan|payg`. A plan-channel error never falls back to pay-as-you-go on its own.

> ⚠️ **Pitfall**: Alibaba's Token Plan docs tell you to store the plan key as `ANTHROPIC_AUTH_TOKEN`. That advice is for people pointing Claude Code at Alibaba models. If your Claude Code signs in with an Anthropic account, setting that variable overrides your login. This script reads only `TOKEN_PLAN_API_KEY` and never `ANTHROPIC_AUTH_TOKEN`.

Check which variables are present (values are never printed):

```bash
python3 scripts/happywan.py --check
```

## Usage

Normally just tell your agent "make a clip with HappyWan: …". By hand:

```bash
# Dry run: request body + estimate, no cost
python3 scripts/happywan.py --prompt "A ginger cat crossing a neon-lit street on a rainy night" --duration 5 --resolution 480P --ratio 9:16

# Submit after confirming (minutes to an hour; run it in the background)
python3 scripts/happywan.py --prompt "A ginger cat crossing a neon-lit street on a rainy night" --duration 5 --resolution 480P --ratio 9:16 --yes

# Reference-to-video: refer to images as 图1, 图2 ("image 1", "image 2") in the prompt
python3 scripts/happywan.py --ref-image ./cat.png --ref-image ./street.jpg --prompt "图1的猫走在图2的街上" --yes

# Resume instead of resubmitting
python3 scripts/happywan.py --resume <task-id>
python3 scripts/happywan.py --pending
```

**How long to wait**: by default the script waits at most 540 s (to stay under the common 10-minute limit on an agent's foreground commands). On timeout it exits with code 3; the task is not lost — fetch it with `--resume`.

- Short clips (under 30 s and 480P): run in the background with `--max-wait 1800`.
- Long clips (30 s or more, or 720P and up): run in the background with `--max-wait 3600`, or use `--no-wait` to get the task ID and `--resume <task-id>` later. In practice `--max-wait 1800` timed out on a 45 s 720P clip and needed one resume.

All options: `python3 scripts/happywan.py --help`. Some defaults differ from the API on purpose: resolution defaults to 480P (the API defaults to the most expensive 1080P), duration to 5 s (the API defaults to -1, model decides, up to 45 s).

## Pricing

Pay-as-you-go, Beijing region, CNY per second (as of 2026-12-10; official pricing prevails):

| Resolution | happywan input / output | happywan-prime input / output |
|---|---|---|
| 480P | 0.3 / 0.3 | 0.27 / 0.45 |
| 720P | 0.6 / 0.6 | 0.54 / 0.9 |
| 1080P | 1.2 / 1.2 | 1.08 / 1.8 |

Both input video (passed for reference / edit / extend) and output video are billed per second; the rate is set by the output resolution. No free tier; failed tasks are not billed.

Subscription plan: Alibaba does not publish a per-second quota rate. One measured sample: a 5 s 480P text-to-video consumed 961.54 quota units; what share that is depends on your plan tier. Video eats quota fast.

## Example

[examples/恐龙谷逃亡](examples/恐龙谷逃亡/) ("Dinosaur Valley Escape"): a 45 s, 720P, single-take reference-to-video clip, with the original (Chinese) prompt and submission parameters (15 beats, 12 reference images).

## For agent audits

We suggest having your own agent audit the code before you use it. Below is everything this skill does outside its own process. The code is a single file, `scripts/happywan.py`.

**Network destinations**

- Subscription plan: `https://token-plan.cn-beijing.maas.aliyuncs.com/api/v1` (submit and query tasks), with your key in the header.
- Pay-as-you-go: `https://{workspace-id}.{region}.maas.aliyuncs.com/api/v1` (same), with your key in the header.
- The result URL returned by the API (plus the last-frame image URL if `--return-last-frame` is set): downloaded without the key.
- Reference video / audio URLs you pass in: read by `ffprobe` (only if installed) to measure duration, without the key.

Nothing else: no telemetry, no reporting, no update checks.

**External commands**

Only the optional `ffprobe`, used to measure reference video/audio durations for the estimate and limit checks. Skipped if not installed; the estimate says so.

**Files written**

- `~/.happywan/tasks/<task-id>.json`: written as soon as the task is accepted; moved to `~/.happywan/tasks/done/` once fetched.
- `~/.happywan/ledger.jsonl`: the ledger, one line per clip.
- The output video at `--output` (default: current directory). A temporary `.part` file while downloading; a jpg if the last frame is requested.

Task files and the ledger contain: the full prompt, local paths or URLs of reference files (not the file contents), parameters, the directory the call was made from, actual seconds and cost. Local only. No keys, no workspace ID.

**What it never does**

- Never prints your key (dry runs show the header as `<已隐藏>`, "hidden") or writes it to any file.
- Reads keys only from environment variables: `TOKEN_PLAN_API_KEY`, or `DASHSCOPE_API_KEY` plus `HAPPYWAN_WORKSPACE_ID`. Never reads `ANTHROPIC_AUTH_TOKEN`.
- Local images/audio are only encoded into requests to the Alibaba Cloud endpoints above — never sent anywhere else.
- Never calls a paid endpoint without `--yes`. Never retries a submission after a network failure.
- Standard library only: no dependencies, no `eval`/`exec`, never executes anything it downloads.

**Audit prompt** (copy it to your agent as is):

```text
Please audit the 0xlouis-happywan skill in the 0xlouis-skills repo before I use it on my machine. Read 0xlouis-happywan/scripts/happywan.py and SKILL.md and verify each point with line numbers:
1. Which hosts does it send network requests to? Which requests carry the API key? Is there any network access besides the Alibaba Cloud Model Studio API, downloading the result URLs the API returns, and ffprobe reading media URLs I pass in myself?
2. Where is the key read from? Can it be printed, or written to a file or log?
3. Which external commands does it run? Which files and directories does it read and write?
4. Any third-party dependencies, eval/exec, or download-then-execute behavior?
5. Without --yes, is it guaranteed not to call a paid endpoint? Can a task be submitted twice and billed twice?
6. What do the ledger and task files record?
Finally, compare against the "For agent audits" section of the README and list anything that doesn't match the code.
```

## Tests

```bash
python3 tests/check_official_bodies.py
```

No API calls, no cost: builds the seven official example requests in dry-run mode and compares them byte for byte, then checks that ten invalid combinations are rejected.

## Author

**0xLouis**

- WeChat Channels: 0xLouis
- GitHub: [zyzlouis](https://github.com/zyzlouis)

Issues and suggestions are welcome.

## License

MIT — see [LICENSE](../LICENSE) at the repo root.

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
- **Ledger**: actual seconds and cost of every clip go to `~/.happywan/ledger.jsonl`
- Local images and audio are inlined as base64 data URIs; media combinations, duration and ratio are validated locally against the official rules

## Test status

| Task | Status |
|---|---|
| Text-to-video | ✅ Ran for real (subscription plan; 5 s 480P, 15 s 480P) |
| Reference-to-video | ✅ Ran for real (subscription plan; multiple local reference images; longest 45 s 720P) |
| Image-to-video (first / last / first + last frame) | Not tested live. Request bodies match the official examples byte for byte |
| Video edit | Not tested live. Request body matches the official example |
| Video extend | Not tested live. Request body matches the official example |
| Pay-as-you-go channel | Not tested live (all live runs used the subscription plan) |

A 5 s 480P text-to-video took about 3 minutes from submission to download.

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

# Submit after confirming (takes minutes; run in background or add --no-wait)
python3 scripts/happywan.py --prompt "A ginger cat crossing a neon-lit street on a rainy night" --duration 5 --resolution 480P --ratio 9:16 --yes

# Reference-to-video: refer to images as 图1, 图2 ("image 1", "image 2") in the prompt
python3 scripts/happywan.py --ref-image ./cat.png --ref-image ./street.jpg --prompt "图1的猫走在图2的街上" --yes

# Resume instead of resubmitting
python3 scripts/happywan.py --resume <task-id>
python3 scripts/happywan.py --pending
```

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

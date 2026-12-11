#!/usr/bin/env python3
"""HappyWan 视频生成：直连阿里云百炼官方接口（非官方脚本）。

只用 Python 标准库（3.9+）。流程：
  1. 不加 --yes：只打印请求体和预估花费，不调用接口、不花钱。
  2. 加 --yes：提交任务，任务号一拿到就写进 ~/.happywan/tasks/，然后轮询、下载、记账。
  3. 断了用 --resume <任务号> 接着取，不重新提交。

两条官方通道：
  plan  订阅套餐（Token Plan）：环境变量 TOKEN_PLAN_API_KEY（sk-sp- 开头），地址固定在北京。
  payg  按量付费：环境变量 DASHSCOPE_API_KEY + HAPPYWAN_WORKSPACE_ID（可选 HAPPYWAN_REGION）。
不读 ANTHROPIC_AUTH_TOKEN：那个变量会覆盖 Claude Code 自己的登录。
"""

from __future__ import annotations

import argparse
import base64
import datetime as _dt
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

VERSION = "0.1.0"

HOME_DIR = Path.home() / ".happywan"
TASKS_DIR = HOME_DIR / "tasks"
DONE_DIR = TASKS_DIR / "done"
LEDGER = HOME_DIR / "ledger.jsonl"

PLAN_BASE = "https://token-plan.cn-beijing.maas.aliyuncs.com/api/v1"
PAYG_REGIONS = ["cn-beijing", "ap-southeast-1", "ap-northeast-1", "eu-central-1", "us-east-1", "cn-hongkong"]
SUBMIT_PATH = "/services/aigc/video-generation/video-synthesis"

# 按量付费单价，元/秒，(输入视频, 输出视频)，只适用北京地域。
# happywan：2026-12-10 百炼控制台模型卡核过（输入和输出同价，价格由输出分辨率决定）。
# happywan-prime：2026-12-09 从官方价格页核的。
# happywan-prime-us 和其他地域：没核过，报“价格未知”。
PRICES = {
    "happywan": {"480P": (0.3, 0.3), "720P": (0.6, 0.6), "1080P": (1.2, 1.2)},
    "happywan-prime": {"480P": (0.27, 0.45), "720P": (0.54, 0.9), "1080P": (1.08, 1.8)},
}
PRICE_NOTE = "happywan 价格 2026-12-10 核于百炼控制台；happywan-prime 价格 2026-12-09 核于官方价格页；仅北京地域"

TASK_TO_REF_TYPE = {"t2v": "auto", "i2v": "auto", "ref": "reference", "edit": "edit", "extend": "extend"}
TERMINAL = {"SUCCEEDED", "FAILED", "CANCELED", "UNKNOWN"}

FRAME_TYPES = {"first_frame", "last_frame"}
REF_TYPES = {"reference_image", "reference_video", "reference_audio"}
IMAGE_TYPES = {"first_frame", "last_frame", "reference_image"}

# Python 3.9 的 mimetypes 不认 heic/heif，自带一张表。
MIME = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".bmp": "image/bmp",
    ".webp": "image/webp", ".heic": "image/heic", ".heif": "image/heif",
    ".tif": "image/tiff", ".tiff": "image/tiff", ".gif": "image/gif",
    ".mp3": "audio/mp3", ".wav": "audio/wav",
}
IMAGE_MAX = 30 * 1024 * 1024
AUDIO_MAX = 15 * 1024 * 1024
BASE64_WARN = 10 * 1024 * 1024
REMOTE_PREFIXES = ("http://", "https://", "oss://")

# 退出码
EXIT_FAIL = 1
EXIT_TIMEOUT = 3      # 等待超时，任务还在，可 --resume
EXIT_UNCERTAIN = 4    # 提交时网络中断，不确定任务是否已创建


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def fail(msg: str, code: int = EXIT_FAIL) -> None:
    print(f"错误：{msg}", file=sys.stderr, flush=True)
    raise SystemExit(code)


def now_str() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------- 通道

def resolve_channel(choice: Optional[str], region_arg: Optional[str], need_key: bool) -> Dict[str, Any]:
    """返回 {name, base, key, region}。key 只放内存，不打印、不落盘。"""
    name = choice
    if not name:
        name = "plan" if os.environ.get("TOKEN_PLAN_API_KEY") else "payg"
    if name == "plan":
        key = os.environ.get("TOKEN_PLAN_API_KEY")
        if need_key and not key:
            fail("走订阅套餐需要环境变量 TOKEN_PLAN_API_KEY（套餐密钥，sk-sp- 开头），现在没有。"
                 "请自己在终端配置，不要把密钥贴进对话。")
        return {"name": "plan", "base": PLAN_BASE, "key": key, "region": "cn-beijing"}
    region = region_arg or os.environ.get("HAPPYWAN_REGION") or "cn-beijing"
    if region not in PAYG_REGIONS:
        fail(f"不支持的地域 {region}，可选：{', '.join(PAYG_REGIONS)}")
    ws = os.environ.get("HAPPYWAN_WORKSPACE_ID")
    key = os.environ.get("DASHSCOPE_API_KEY")
    if need_key:
        missing = [n for n, v in (("DASHSCOPE_API_KEY", key), ("HAPPYWAN_WORKSPACE_ID", ws)) if not v]
        if missing:
            fail("走按量付费需要环境变量：" + "、".join(missing) + "。现在没有。"
                 "（如果你订的是百炼订阅套餐，配 TOKEN_PLAN_API_KEY 就会自动走套餐。）")
    base = f"https://{ws or '<业务空间ID>'}.{region}.maas.aliyuncs.com/api/v1"
    return {"name": "payg", "base": base, "key": key, "region": region}


def channel_label(ch: Dict[str, Any]) -> str:
    if ch["name"] == "plan":
        return "订阅套餐（Token Plan，扣套餐额度）"
    return f"按量付费（{ch['region']}，按秒计费）"


# ---------------------------------------------------------------- HTTP

class NetError(Exception):
    pass


class ApiError(Exception):
    def __init__(self, status: int, body: str):
        super().__init__(f"HTTP {status}")
        self.status = status
        self.body = body


def http_json(method: str, url: str, headers: Dict[str, str], body: Optional[dict] = None,
              timeout: int = 60) -> dict:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        raise ApiError(exc.code, exc.read().decode("utf-8", errors="replace"))
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, OSError) as exc:
        raise NetError(str(getattr(exc, "reason", exc)))
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        raise ApiError(200, raw)


def auth_headers(ch: Dict[str, Any]) -> Dict[str, str]:
    return {"Authorization": f"Bearer {ch['key']}", "Content-Type": "application/json"}


# ---------------------------------------------------------------- 素材

class MediaAction(argparse.Action):
    """几种素材参数都追加到同一个列表，保持命令行里的先后顺序。"""

    def __call__(self, parser, namespace, values, option_string=None):
        items = getattr(namespace, "media", None) or []
        items.append((self.const, values))
        namespace.media = items


def probe_seconds(src: str) -> Optional[float]:
    """用 ffprobe 量时长（本地文件或 http(s) 地址），量不到返回 None。"""
    if not shutil.which("ffprobe"):
        return None
    if not (src.startswith(("http://", "https://")) or Path(src).expanduser().exists()):
        return None
    target = src if src.startswith(("http://", "https://")) else str(Path(src).expanduser())
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", target],
            capture_output=True, text=True, timeout=45,
        )
        return round(float(out.stdout.strip()), 2)
    except (subprocess.SubprocessError, ValueError, OSError):
        return None


def build_media(raw: List[Tuple[str, str]]) -> Tuple[List[dict], List[dict]]:
    """返回 (发给接口的 media, 用于打印/记账的素材摘要)。摘要里不出现 base64。"""
    media: List[dict] = []
    summary: List[dict] = []
    for mtype, value in raw:
        info: Dict[str, Any] = {"type": mtype}
        if value.startswith(REMOTE_PREFIXES):
            url = value
            info["source"] = value
        elif value.startswith("data:"):
            if mtype == "reference_video":
                fail("参考视频不支持内嵌编码，只能传 http(s):// 或 oss:// 地址。")
            url = value
            info["source"] = f"data URI（{len(value)} 字符）"
        else:
            p = Path(value).expanduser()
            if not p.is_file():
                fail(f"找不到素材文件：{value}")
            if mtype == "reference_video":
                fail(f"参考视频只能传地址（http(s):// 或 oss://），官方不支持内嵌编码。"
                     f"本地视频 {p} 请先放到能公网访问的地址再传。")
            mime = MIME.get(p.suffix.lower())
            if not mime:
                fail(f"不认识的素材格式：{p.name}。图片支持 {', '.join(k for k, v in MIME.items() if v.startswith('image'))}；"
                     f"音频支持 .mp3、.wav")
            is_img = mtype in IMAGE_TYPES
            if is_img and not mime.startswith("image/"):
                fail(f"{mtype} 要传图片，{p.name} 不是图片")
            if mtype == "reference_audio" and not mime.startswith("audio/"):
                fail(f"reference_audio 要传 mp3 或 wav，{p.name} 不是")
            size = p.stat().st_size
            limit = IMAGE_MAX if is_img else AUDIO_MAX
            if size > limit:
                fail(f"{p.name} 有 {size / 1048576:.1f} MB，超过官方上限 {limit // 1048576} MB")
            if size > BASE64_WARN:
                log(f"提醒：{p.name} 有 {size / 1048576:.1f} MB，官方不建议大文件用内嵌编码，可能失败。")
            url = f"data:{mime};base64," + base64.b64encode(p.read_bytes()).decode("ascii")
            info["source"] = str(p.resolve())
            info["bytes"] = size
        if mtype in ("reference_video", "reference_audio"):
            info["seconds"] = probe_seconds(value)
        media.append({"type": mtype, "url": url})
        summary.append(info)
    return media, summary


def infer_task(types: List[str]) -> str:
    s = set(types)
    if not s:
        return "t2v"
    if s & FRAME_TYPES:
        return "i2v"
    return "ref"


def validate(task: str, types: List[str], summary: List[dict], prompt: Optional[str],
             ratio: Optional[str], duration: Optional[int]) -> Tuple[str, int, List[str]]:
    """按官方规则检查，返回最终 (ratio, duration, 提示)。"""
    notes: List[str] = []
    s = set(types)
    count = {t: types.count(t) for t in s}
    if not prompt and not types:
        fail("提示词和素材至少给一个（--prompt / --prompt-file，或素材参数）。")
    if prompt and len(prompt) > 25000:
        notes.append(f"提示词 {len(prompt)} 字符，超过 25000 的部分接口会自动截断。")
    if s & FRAME_TYPES and s & REF_TYPES:
        fail("首帧/尾帧 和 参考图/参考视频/参考音频 不能在同一次请求里混用（官方规则）。")
    for t, cap in (("first_frame", 1), ("last_frame", 1), ("reference_image", 50),
                   ("reference_video", 10), ("reference_audio", 10)):
        if count.get(t, 0) > cap:
            fail(f"{t} 最多 {cap} 个，现在 {count[t]} 个。")
    for kind in ("reference_video", "reference_audio"):
        secs = [m.get("seconds") for m in summary if m["type"] == kind]
        known = [x for x in secs if x is not None]
        for x in known:
            if not (2 <= x <= 45.5):
                fail(f"{kind} 单段要在 2 到 45 秒之间，有一段是 {x} 秒。")
        if sum(known) > 45.5:
            fail(f"{kind} 总时长不能超过 45 秒，现在约 {sum(known):.1f} 秒。")

    if task == "t2v":
        if types:
            fail("文生视频（--task t2v）不传素材；要用图片请用 --task i2v 或 ref。")
    elif task == "i2v":
        if not (s & FRAME_TYPES) or s - FRAME_TYPES:
            fail("图生视频（--task i2v）只传 --first-frame 和/或 --last-frame。")
    elif task == "ref":
        if not (s & REF_TYPES) or s - REF_TYPES:
            fail("参考生视频（--task ref）只传 --ref-image / --ref-video / --ref-audio，至少一个。")
    elif task == "edit":
        if "reference_video" not in s or s & FRAME_TYPES:
            fail("视频编辑（--task edit）要传 --ref-video（待编辑的视频），不能传首尾帧。")
    elif task == "extend":
        if s != {"reference_video"}:
            fail("视频延长（--task extend）只能传 --ref-video，不能带图片或音频（官方规则）。")

    if task in ("edit", "extend"):
        if ratio not in (None, "adaptive"):
            fail(f"{task} 任务的比例必须是 adaptive（官方规则），不要传 --ratio {ratio}。")
        ratio = "adaptive"
    if task == "edit":
        if duration not in (None, -1):
            fail("编辑任务的时长必须是 -1（输出约等于输入视频长度），不要传 --duration。")
        duration = -1
    if ratio is None:
        ratio = "adaptive"
    if duration is None:
        duration = -1 if task == "extend" else 5
    if duration != -1 and not (2 <= duration <= 45):
        fail(f"时长要是 2 到 45 的整数，或 -1（模型自己定），现在是 {duration}。")
    return ratio, duration, notes


# ---------------------------------------------------------------- 费用

def estimate(model: str, resolution: str, task: str, duration: int, summary: List[dict],
             channel: Dict[str, Any]) -> Dict[str, Any]:
    """出片前的预估。拿不准的地方照实说，不编数。"""
    vids = [m.get("seconds") for m in summary if m["type"] == "reference_video"]
    in_known = all(v is not None for v in vids)
    in_secs = round(sum(v for v in vids if v is not None), 2)
    notes: List[str] = []
    if vids and not in_known:
        notes.append("有参考视频的时长量不到（没有 ffprobe 或是 oss:// 地址），预估不含这部分输入费用。")

    out_upper = False
    if task == "edit":
        out_secs = in_secs if in_known else None
        notes.append("编辑任务输出时长约等于输入视频时长。")
    elif duration == -1:
        out_secs = 45.0
        out_upper = True
        notes.append("时长是 -1（模型自己定，2 到 45 秒），按上限 45 秒算，实际多半更少。")
    else:
        out_secs = float(duration)
        if task == "extend":
            notes.append("单向延长：时长是延长出来那段；双向延长：时长是总长。输入视频也收费。")

    price_model = model
    if channel["name"] == "plan":
        price_model = "happywan"   # 参照价：同样这条片按量付费标准版多少钱
    table = PRICES.get(price_model)
    price = table.get(resolution) if table else None
    if channel["name"] == "payg" and channel["region"] != "cn-beijing":
        price = None
        notes.append(f"{channel['region']} 地域的价格没核过。")
    if price is None:
        cny = None
        notes.append(f"{price_model} 在这个地域/档位的价格没核过，报不出钱数。")
    else:
        pin, pout = price
        cny = round((in_secs * pin if vids else 0) + (out_secs or 0) * pout, 2) if out_secs is not None else None
    res = {
        "input_video_seconds": in_secs if vids else 0.0,
        "output_video_seconds": out_secs,
        "output_is_upper_bound": out_upper,
        "unit_price_cny_per_sec": {"input": price[0], "output": price[1]} if price else None,
        "price_note": PRICE_NOTE,
        "notes": notes,
    }
    if channel["name"] == "plan":
        res["charged_as"] = "订阅套餐额度（脚本算不出扣多少，以百炼控制台用量统计为准）"
        res["payg_equivalent_cny"] = cny
    else:
        res["charged_as"] = "按量付费"
        res["estimated_cny"] = cny
    return res


def actual_cost(model: str, usage: dict, channel_name: str, region: str) -> Dict[str, Any]:
    sr = usage.get("SR")
    res_key = f"{sr}P" if sr else None
    in_s = float(usage.get("input_video_duration") or 0)
    out_s = float(usage.get("output_video_duration") or usage.get("duration") or 0)
    price_model = "happywan" if channel_name == "plan" else model
    price = PRICES.get(price_model, {}).get(res_key) if (res_key and region == "cn-beijing") else None
    cny = round(in_s * price[0] + out_s * price[1], 2) if price else None
    out: Dict[str, Any] = {"input_video_seconds": in_s, "output_video_seconds": out_s, "resolution": res_key}
    if channel_name == "plan":
        out["charged_as"] = "订阅套餐额度"
        out["cost_cny"] = None
        out["payg_equivalent_cny"] = cny
    else:
        out["charged_as"] = "按量付费"
        out["cost_cny"] = cny
    return out


# ---------------------------------------------------------------- 落盘

def ensure_dirs() -> None:
    DONE_DIR.mkdir(parents=True, exist_ok=True)


def task_file(task_id: str) -> Path:
    return TASKS_DIR / f"{task_id}.json"


def write_json_atomic(path: Path, data: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def ledger_has(task_id: str) -> bool:
    if not LEDGER.exists():
        return False
    with LEDGER.open(encoding="utf-8") as fh:
        for line in fh:
            try:
                if json.loads(line).get("task_id") == task_id:
                    return True
            except json.JSONDecodeError:
                continue
    return False


def ledger_append(row: dict) -> None:
    HOME_DIR.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def resolve_output(arg: Optional[str], fmt: str, cwd: Path) -> Tuple[Optional[Path], Path]:
    """返回 (指定的文件路径或 None, 目录)。文件名里要带任务号时，提交后再定。"""
    if not arg:
        return None, cwd
    p = Path(arg).expanduser()
    if not p.is_absolute():
        p = cwd / p
    if arg.endswith(("/", os.sep)) or p.is_dir():
        return None, p
    if p.suffix.lower() not in (".mp4", ".mov"):
        p = p.with_name(p.name + f".{fmt}")
    return p, p.parent


def unique_path(p: Path) -> Path:
    if not p.exists():
        return p
    i = 2
    while True:
        q = p.with_name(f"{p.stem}_{i}{p.suffix}")
        if not q.exists():
            return q
        i += 1


# ---------------------------------------------------------------- 轮询和下载

def poll(ch: Dict[str, Any], task_id: str, interval: int, max_wait: int) -> dict:
    url = f"{ch['base']}/tasks/{urllib.parse.quote(task_id)}"
    headers = {"Authorization": f"Bearer {ch['key']}"}
    deadline = time.monotonic() + max_wait
    net_errors = 0
    last = None
    while True:
        try:
            data = http_json("GET", url, headers, timeout=60)
            net_errors = 0
        except NetError as exc:
            net_errors += 1
            log(f"查询时网络出错（第 {net_errors} 次）：{exc}，稍后重试。")
            if net_errors >= 6:
                fail(f"连续 {net_errors} 次查询都连不上。任务还在，网络好了用 --resume {task_id} 接着取。",
                     EXIT_TIMEOUT)
            time.sleep(min(interval, 10) * net_errors)
            continue
        except ApiError as exc:
            if exc.status >= 500:
                net_errors += 1
                log(f"查询时服务端返回 {exc.status}，稍后重试：{exc.body[:300]}")
                if net_errors >= 6:
                    fail(f"服务端连续出错。用 --resume {task_id} 稍后再取。", EXIT_TIMEOUT)
                time.sleep(interval)
                continue
            fail(f"查询失败 HTTP {exc.status}，接口原文：{exc.body}")
        out = data.get("output") or {}
        status = out.get("task_status", "?")
        if status != last:
            log(f"[{time.strftime('%H:%M:%S')}] 任务 {task_id}：{status}")
            last = status
        if status in TERMINAL:
            return data
        if time.monotonic() >= deadline:
            fail(f"等了 {max_wait} 秒还没出来。任务没丢，也不要重新提交；"
                 f"用 --resume {task_id} 接着取（可以在后台跑）。", EXIT_TIMEOUT)
        time.sleep(interval)


def download(url: str, dest: Path) -> int:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": f"happywan-skill/{VERSION}"})
    for attempt in range(1, 4):
        try:
            with urllib.request.urlopen(req, timeout=300) as resp, open(part, "wb") as fh:
                shutil.copyfileobj(resp, fh, 1024 * 1024)
            part.replace(dest)
            return dest.stat().st_size
        except (urllib.error.URLError, socket.timeout, OSError) as exc:
            log(f"下载第 {attempt} 次失败：{exc}")
            time.sleep(5 * attempt)
    fail(f"下载失败。链接 24 小时内有效，可以稍后用 --resume 再取。")
    return 0


def finish(ch: Dict[str, Any], task_id: str, record: dict, interval: int, max_wait: int,
           output_override: Optional[str]) -> None:
    data = poll(ch, task_id, interval, max_wait)
    out = data.get("output") or {}
    usage = data.get("usage") or {}
    status = out.get("task_status")
    tf = task_file(task_id)

    if status != "SUCCEEDED":
        if status == "UNKNOWN":
            log("接口说任务不存在或状态未知。常见原因：通道不对（套餐的任务要用套餐查，按量付费的同理），"
                "或者已经超过 24 小时。不要因此直接重新提交，先确认原因。")
        log("接口原文：" + json.dumps(data, ensure_ascii=False))
        if status in ("FAILED", "CANCELED") and not ledger_has(task_id):
            ledger_append({**ledger_base(record, task_id), "status": status,
                           "error": {"code": out.get("code"), "message": out.get("message")},
                           "cost": {"cost_cny": 0, "note": "失败不收费"}})
            if tf.exists():
                tf.replace(DONE_DIR / tf.name)
        fail(f"任务结束，状态 {status}：{out.get('code') or ''} {out.get('message') or ''}".strip())

    video_url = out.get("video_url")
    if not video_url:
        fail("任务成功但接口没给 video_url，原文：" + json.dumps(data, ensure_ascii=False))

    fmt = out.get("output_format") or usage.get("output_format") or record.get("format") or "mp4"
    if output_override:
        fixed, folder = resolve_output(output_override, fmt, Path.cwd())
    else:
        fixed = Path(record["output_file"]) if record.get("output_file") else None
        folder = Path(record.get("output_dir") or Path.cwd())
    if fixed is None:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        fixed = folder / f"happywan_{stamp}_{task_id[:8]}.{fmt}"
    dest = unique_path(fixed)
    log(f"下载到：{dest}")
    size = download(video_url, dest)

    last_frame_path = None
    if out.get("last_frame_url"):
        last_frame_path = unique_path(dest.with_name(dest.stem + "_last_frame.jpg"))
        download(out["last_frame_url"], last_frame_path)

    cost = actual_cost(record.get("model", "happywan"), usage, ch["name"], ch["region"])
    row = {**ledger_base(record, task_id), "status": "SUCCEEDED", "usage": usage, "cost": cost,
           "video_url": video_url, "video_url_note": "官方链接，24 小时内有效，可直接当 --ref-video 用",
           "file": str(dest), "last_frame_file": str(last_frame_path) if last_frame_path else None,
           "bytes": size, "finished_at": now_str()}
    if not ledger_has(task_id):
        ledger_append(row)
    else:
        log("账本里已有这个任务号，不重复记账。")
    if tf.exists():
        tf.replace(DONE_DIR / tf.name)

    if ch["name"] == "plan":
        eq = cost.get("payg_equivalent_cny")
        log("花费：走的是订阅套餐，扣的是套餐额度，脚本算不出扣了多少，去百炼控制台的用量统计看。"
            + (f"同样这条片按量付费标准版约 {eq} 元（参照）。" if eq is not None else ""))
    else:
        log(f"花费：输入 {cost['input_video_seconds']} 秒 + 输出 {cost['output_video_seconds']} 秒，"
            f"{'约 ' + str(cost['cost_cny']) + ' 元' if cost['cost_cny'] is not None else '价格未知'}。")
    print(json.dumps({"status": "SUCCEEDED", "task_id": task_id, "channel": ch["name"], "file": str(dest),
                      "video_url": video_url,
                      "last_frame_file": row["last_frame_file"], "bytes": size,
                      "usage": usage, "cost": cost, "ledger": str(LEDGER)}, ensure_ascii=False, indent=2))


def ledger_base(record: dict, task_id: str) -> dict:
    keys = ("submitted_at", "channel", "region", "model", "task", "prompt", "media", "parameters", "caller_cwd",
            "estimate")
    return {"time": now_str(), "task_id": task_id, **{k: record.get(k) for k in keys}}


# ---------------------------------------------------------------- 命令

def cmd_check() -> None:
    def has(name: str) -> str:
        return "已设置" if os.environ.get(name) else "未设置"
    plan = bool(os.environ.get("TOKEN_PLAN_API_KEY"))
    payg = bool(os.environ.get("DASHSCOPE_API_KEY") and os.environ.get("HAPPYWAN_WORKSPACE_ID"))
    print(json.dumps({
        "TOKEN_PLAN_API_KEY": has("TOKEN_PLAN_API_KEY"),
        "DASHSCOPE_API_KEY": has("DASHSCOPE_API_KEY"),
        "HAPPYWAN_WORKSPACE_ID": has("HAPPYWAN_WORKSPACE_ID"),
        "HAPPYWAN_REGION": os.environ.get("HAPPYWAN_REGION") or "未设置（默认 cn-beijing）",
        "default_channel": "plan（订阅套餐）" if plan else ("payg（按量付费）" if payg else "无可用通道"),
        "ffprobe": bool(shutil.which("ffprobe")),
        "data_dir": str(HOME_DIR),
    }, ensure_ascii=False, indent=2))


def cmd_pending() -> None:
    rows = []
    if TASKS_DIR.exists():
        for f in sorted(TASKS_DIR.glob("*.json")):
            try:
                r = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            rows.append({"task_id": r.get("task_id"), "submitted_at": r.get("submitted_at"),
                         "channel": r.get("channel"), "task": r.get("task"),
                         "output": r.get("output_file") or r.get("output_dir"), "caller_cwd": r.get("caller_cwd")})
    print(json.dumps({"pending": rows, "note": "任务号 24 小时内有效；用 --resume <任务号> 接着取"},
                     ensure_ascii=False, indent=2))


def cmd_resume(args) -> None:
    task_id = args.resume
    tf = task_file(task_id)
    done = DONE_DIR / f"{task_id}.json"
    if tf.exists():
        record = json.loads(tf.read_text(encoding="utf-8"))
    elif done.exists():
        record = json.loads(done.read_text(encoding="utf-8"))
        log("这个任务已经取回过（在 done/ 里）。再取一次只重新下载，不会重复记账。")
    else:
        record = {"task_id": task_id, "channel": args.channel, "caller_cwd": str(Path.cwd()),
                  "output_dir": str(Path.cwd())}
        log("本机没有这个任务号的记录，按当前参数去查。")
    ch_name = args.channel or record.get("channel")
    ch = resolve_channel(ch_name, args.region or record.get("region"), need_key=True)
    log(f"通道：{channel_label(ch)}")
    finish(ch, task_id, record, args.interval, args.max_wait, args.output)


def cmd_submit(args) -> None:
    prompt = args.prompt
    if args.prompt_file:
        try:
            prompt = Path(args.prompt_file).expanduser().read_text(encoding="utf-8").strip()
        except OSError as exc:
            fail(f"读不了提示词文件：{exc}")
    raw_media: List[Tuple[str, str]] = getattr(args, "media", None) or []
    types = [t for t, _ in raw_media]
    task = args.task or infer_task(types)
    media, summary = build_media(raw_media)
    ratio, duration, notes = validate(task, types, summary, prompt, args.ratio, args.duration)

    ch = resolve_channel(args.channel, args.region, need_key=args.yes)
    if ch["name"] == "plan" and args.model != "happywan":
        notes.append(f"订阅套餐的官方页只列了 happywan，没列 {args.model}，可能会报错。")

    parameters: Dict[str, Any] = {
        "reference_task_type": TASK_TO_REF_TYPE[task],
        "resolution": args.resolution,
        "ratio": ratio,
        "duration": duration,
        "audio": not args.no_audio,
    }
    if args.return_last_frame:
        parameters["return_last_frame"] = True
    if args.format:
        parameters["output_format"] = args.format
    if args.watermark:
        parameters["watermark"] = True
    if ch["name"] == "plan" and (args.return_last_frame or args.format or args.watermark):
        notes.append("套餐页的 HappyWan 参数表没列 return_last_frame / output_format / watermark，套餐通道下没实测。")

    inputs: Dict[str, Any] = {}
    if prompt:
        inputs["prompt"] = prompt
    if media:
        inputs["media"] = media
    body = {"model": args.model, "input": inputs, "parameters": parameters}
    est = estimate(args.model, args.resolution, task, duration, summary, ch)

    cwd = Path.cwd()
    fmt = args.format or "mp4"
    out_file, out_dir = resolve_output(args.output, fmt, cwd)

    shown_media = [{"type": m["type"], "url": (m["url"] if not m["url"].startswith("data:")
                                               else m["url"][:40] + f"…（内嵌编码，共 {len(m['url'])} 字符）")}
                   for m in media]
    shown_body = {**body, "input": {**inputs, **({"media": shown_media} if media else {})}}

    plan_view = {
        "mode": "SUBMIT" if args.yes else "DRY_RUN（没调用接口，没花钱）",
        "channel": ch["name"], "channel_label": channel_label(ch),
        "endpoint": ch["base"] + SUBMIT_PATH,
        "headers": {"Authorization": "Bearer <已隐藏>", "Content-Type": "application/json",
                    "X-DashScope-Async": "enable"},
        "task": task, "body": shown_body, "estimate": est,
        "output": str(out_file) if out_file else f"{out_dir}/happywan_<时间>_<任务号前8位>.{fmt}",
        "notes": notes,
    }
    if not args.yes:
        print(json.dumps(plan_view, ensure_ascii=False, indent=2))
        log("这是试跑。把预估报给用户，用户同意后加 --yes 才会真正提交。")
        return

    for n in notes:
        log("提醒：" + n)
    log(f"通道：{channel_label(ch)}；任务：{task}；模型 {args.model}；{args.resolution}；时长 {duration}")
    if ch["name"] == "plan":
        log(f"花费：扣套餐额度（脚本算不出扣多少）；同样的片按量付费标准版参照价 {est.get('payg_equivalent_cny')} 元")
    else:
        log(f"预估花费：{est.get('estimated_cny')} 元")

    ensure_dirs()
    headers = {**auth_headers(ch), "X-DashScope-Async": "enable"}
    try:
        created = http_json("POST", ch["base"] + SUBMIT_PATH, headers, body, timeout=120)
    except NetError as exc:
        fail(f"提交时网络中断（{exc}）。不确定任务是否已经创建，所以不要直接重发，否则可能扣两次。"
             f"先去百炼控制台看有没有这条任务，或等几分钟后再决定。", EXIT_UNCERTAIN)
    except ApiError as exc:
        fail(f"提交被拒绝 HTTP {exc.status}，没有创建任务、没有扣费。接口原文：{exc.body}"
             + ("\n（订阅套餐这条报错时，脚本不会自动改走按量付费；那是另一笔钱，要用户点头。）"
                if ch["name"] == "plan" else ""))
    task_id = (created.get("output") or {}).get("task_id")
    if not task_id:
        fail("接口没返回任务号，原文：" + json.dumps(created, ensure_ascii=False))

    record = {
        "task_id": task_id, "submitted_at": now_str(), "channel": ch["name"], "region": ch["region"],
        "model": args.model, "task": task, "prompt": prompt, "media": summary,
        "parameters": parameters, "caller_cwd": str(cwd), "format": fmt,
        "output_file": str(out_file) if out_file else None, "output_dir": str(out_dir),
        "estimate": est, "request_id": created.get("request_id"),
    }
    write_json_atomic(task_file(task_id), record)
    log(f"任务已提交：{task_id}（已记到 {task_file(task_id)}；24 小时内有效，断了用 --resume 接着取，不要重新提交）")

    if args.no_wait:
        print(json.dumps({"status": "SUBMITTED", "task_id": task_id, "channel": ch["name"],
                          "resume": f"--resume {task_id}"}, ensure_ascii=False, indent=2))
        return
    finish(ch, task_id, record, args.interval, args.max_wait, None)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="happywan.py",
        description="HappyWan 视频生成（阿里云百炼官方接口）。不加 --yes 只试跑、不花钱。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""任务类型（--task，不写时按素材推断：无素材=t2v，首尾帧=i2v，参考素材=ref）：
  t2v     文生视频          只给提示词
  i2v     图生视频          --first-frame / --last-frame（可都给）
  ref     参考生视频        --ref-image / --ref-video / --ref-audio，提示词里用“图1”“视频1”“音频1”指代
  edit    视频编辑          --ref-video（必须显式写 --task edit），比例自动 adaptive，时长自动 -1
  extend  视频延长          只能 --ref-video（必须显式写 --task extend），比例自动 adaptive

素材：图片和音频可以是本地文件（自动转内嵌编码）、http(s):// 或 oss:// 地址；
      视频只能是地址，官方不支持内嵌编码。

例子：
  happywan.py --prompt "雨夜霓虹街头，一只橘猫走过" --duration 5 --resolution 480P          # 试跑，报预估
  happywan.py --prompt "雨夜霓虹街头，一只橘猫走过" --duration 5 --resolution 480P --yes    # 真提交
  happywan.py --first-frame ./a.png --prompt "镜头缓缓推进" --ratio 9:16 --yes
  happywan.py --task edit --ref-video https://x/clip.mp4 --prompt "转成黏土风格" --yes
  happywan.py --resume <任务号>        # 接着取，不重新提交
  happywan.py --pending                # 列出提交了还没取回的任务
  happywan.py --check                  # 看环境变量在不在（不打印值）

数据：任务号存 ~/.happywan/tasks/，花费账本 ~/.happywan/ledger.jsonl。""",
    )
    p.add_argument("--version", action="version", version=VERSION)
    g = p.add_argument_group("动作")
    g.add_argument("--yes", action="store_true", help="真正提交（会花钱或扣额度）。不加只试跑")
    g.add_argument("--resume", metavar="TASK_ID", help="接着取已有任务，不重新提交")
    g.add_argument("--pending", action="store_true", help="列出还没取回的任务")
    g.add_argument("--check", action="store_true", help="检查环境变量（只说有没有）")
    g.add_argument("--no-wait", action="store_true", help="提交后立刻返回任务号，之后用 --resume 取")

    g = p.add_argument_group("内容")
    g.add_argument("--prompt", help="提示词")
    g.add_argument("--prompt-file", help="从文件读提示词（UTF-8）")
    g.add_argument("--task", choices=list(TASK_TO_REF_TYPE), help="任务类型，见下方说明")
    g.add_argument("--first-frame", action=MediaAction, const="first_frame", metavar="图", help="首帧图")
    g.add_argument("--last-frame", action=MediaAction, const="last_frame", metavar="图", help="尾帧图")
    g.add_argument("--ref-image", action=MediaAction, const="reference_image", metavar="图", help="参考图，可多次")
    g.add_argument("--ref-video", action=MediaAction, const="reference_video", metavar="地址", help="参考视频地址，可多次")
    g.add_argument("--ref-audio", action=MediaAction, const="reference_audio", metavar="音频", help="参考音频，可多次")

    g = p.add_argument_group("参数")
    g.add_argument("--model", default="happywan",
                   help="happywan（标准版，默认）/ happywan-prime（优速版，更贵）/ happywan-prime-us")
    g.add_argument("--resolution", default="480P", choices=["480P", "720P", "1080P"],
                   help="默认 480P（每次都显式发，接口自己的默认是最贵的 1080P）")
    g.add_argument("--ratio", choices=["adaptive", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"],
                   help="默认 adaptive")
    g.add_argument("--duration", type=int, help="2 到 45 秒，或 -1 由模型定。默认 5（延长默认 -1，编辑固定 -1）")
    g.add_argument("--no-audio", action="store_true", help="不要声音（接口默认有声，开关同价）")
    g.add_argument("--return-last-frame", action="store_true", help="同时返回尾帧图")
    g.add_argument("--format", choices=["mp4", "mov"], help="输出格式，不传则用接口默认 mp4")
    g.add_argument("--watermark", action="store_true", help="加水印")

    g = p.add_argument_group("通道和输出")
    g.add_argument("--channel", choices=["plan", "payg"],
                   help="plan=订阅套餐，payg=按量付费。不写时：有 TOKEN_PLAN_API_KEY 就走 plan")
    g.add_argument("--region", choices=PAYG_REGIONS, help="按量付费的地域，默认 HAPPYWAN_REGION 或 cn-beijing")
    g.add_argument("--output", help="输出文件或目录。默认存到当前目录")
    g.add_argument("--interval", type=int, default=15, help="轮询间隔秒，默认 15（官方建议）")
    g.add_argument("--max-wait", type=int, default=540,
                   help="最长等多少秒，默认 540。超时任务不丢，用 --resume 接着取")
    return p


def main() -> None:
    args = build_parser().parse_args()
    if args.check:
        return cmd_check()
    if args.pending:
        return cmd_pending()
    if args.resume:
        return cmd_resume(args)
    cmd_submit(args)


if __name__ == "__main__":
    main()

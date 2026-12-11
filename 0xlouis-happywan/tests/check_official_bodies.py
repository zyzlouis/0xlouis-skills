#!/usr/bin/env python3
"""试跑模式下，脚本生成的请求体要和官方七个示例逐字对上；违规组合要被拦下。

不调用接口、不花钱。官方示例抄自阿里云百炼《HappyWan 视频生成 API 参考》（2026-12-10 抓取），
示例里用的是 happywan-prime，这里也传 --model happywan-prime 以便逐字比较。
用法：python3 tests/check_official_bodies.py
"""

import json
import os
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "happywan.py"
DOC = "https://help-static-aliyun-doc.aliyuncs.com/file-manage-files/zh-CN"
FIRST = f"{DOC}/20260414/welyei/wan2.7-i2v-first-frame.webp"
LAST = f"{DOC}/20260414/zongha/wan2.7-i2v-last-frame.webp"
EDIT_VIDEO = f"{DOC}/20260402/ldnfdf/wan2.7-videoedit-style-change.mp4"
R_GIRL = f"{DOC}/20260408/sjuytr/wan-r2v-object-girl.jpg"
R_ROLE = f"{DOC}/20260129/qigswt/wan-r2v-role2.mp4"
R_OBJ3 = f"{DOC}/20260129/rtjeqf/wan-r2v-object3.png"
R_OBJ4 = f"{DOC}/20260129/qpzxps/wan-r2v-object4.png"
R_BG5 = f"{DOC}/20260129/wfjikw/wan-r2v-backgroud5.png"


def params(task_type, duration=5):
    return {"reference_task_type": task_type, "resolution": "720P", "ratio": "adaptive",
            "duration": duration, "audio": True}


P_T2V = "一只小猫在月光下的屋顶上奔跑，城市的霓虹灯在远处闪烁，电影级画质，流畅运镜。"
P_FIRST = "清晨太阳刚刚升起，南瓜地里一颗挂着露珠的小南瓜缓缓裂开，从裂缝中透出金光。"
P_LAST = "南瓜裂开后，一只小兔子在南瓜中央出现，镜头缓缓推进。"
P_FL = ("清晨太阳刚刚升起，在南瓜地里面，有一颗小南瓜上面挂着露珠，突然小南瓜咔擦一声，出现了裂缝，"
        "从裂缝中透出金光，小南瓜伴随着金光裂开，出现一团白雾，一只小兔子在南瓜裂开的南瓜中央出现。")
P_REF = ("视频1抱着图3，在图4的椅子上弹奏一支舒缓的乡村民谣，并说道：\"今天的阳光真好。\""
         "图1手中拿着图2，路过视频1，把手中的图2放到视频1旁边的桌子上，并说道：\"真好听，能不能再唱一遍\"。")
P_EDIT = "将整个画面转换为黏土风格"
P_EXT = "将视频1向后延长，面包师端上刷好的面包，将刷子放到一旁，镜头跟随面包师，去斜后方的烤炉进行烤制"

CASES = [
    ("文生视频", ["--prompt", P_T2V, "--resolution", "720P", "--duration", "5"],
     {"model": "happywan-prime", "input": {"prompt": P_T2V}, "parameters": params("auto")}),
    ("首帧生视频", ["--prompt", P_FIRST, "--first-frame", FIRST, "--resolution", "720P", "--duration", "5"],
     {"model": "happywan-prime", "input": {"prompt": P_FIRST, "media": [{"type": "first_frame", "url": FIRST}]},
      "parameters": params("auto")}),
    ("尾帧生视频", ["--prompt", P_LAST, "--last-frame", LAST, "--resolution", "720P", "--duration", "5"],
     {"model": "happywan-prime", "input": {"prompt": P_LAST, "media": [{"type": "last_frame", "url": LAST}]},
      "parameters": params("auto")}),
    ("首尾帧生视频", ["--prompt", P_FL, "--first-frame", FIRST, "--last-frame", LAST,
                      "--resolution", "720P", "--duration", "5"],
     {"model": "happywan-prime", "input": {"prompt": P_FL, "media": [
         {"type": "first_frame", "url": FIRST}, {"type": "last_frame", "url": LAST}]},
      "parameters": params("auto")}),
    ("参考生视频", ["--prompt", P_REF, "--ref-image", R_GIRL, "--ref-video", R_ROLE, "--ref-image", R_OBJ3,
                    "--ref-image", R_OBJ4, "--ref-image", R_BG5, "--resolution", "720P", "--duration", "5"],
     {"model": "happywan-prime", "input": {"prompt": P_REF, "media": [
         {"type": "reference_image", "url": R_GIRL}, {"type": "reference_video", "url": R_ROLE},
         {"type": "reference_image", "url": R_OBJ3}, {"type": "reference_image", "url": R_OBJ4},
         {"type": "reference_image", "url": R_BG5}]},
      "parameters": params("reference")}),
    # 编辑：不传 ratio / duration，看脚本会不会自动设成 adaptive / -1
    ("视频编辑", ["--task", "edit", "--prompt", P_EDIT, "--ref-video", EDIT_VIDEO, "--resolution", "720P"],
     {"model": "happywan-prime", "input": {"prompt": P_EDIT, "media": [
         {"type": "reference_video", "url": EDIT_VIDEO}]}, "parameters": params("edit", -1)}),
    # 延长：不传 duration，默认 -1，和官方示例一致
    ("视频延长", ["--task", "extend", "--prompt", P_EXT, "--ref-video", EDIT_VIDEO, "--resolution", "720P"],
     {"model": "happywan-prime", "input": {"prompt": P_EXT, "media": [
         {"type": "reference_video", "url": EDIT_VIDEO}]}, "parameters": params("extend", -1)}),
]


def tiny_png(path: Path) -> None:
    w, h = 320, 240

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + b"\xff\x80\x00" * w for _ in range(h))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def run(extra, channel="payg"):
    env = {k: v for k, v in os.environ.items()
           if k not in ("TOKEN_PLAN_API_KEY", "DASHSCOPE_API_KEY", "HAPPYWAN_WORKSPACE_ID")}
    return subprocess.run([sys.executable, str(SCRIPT), "--channel", channel, *extra],
                          capture_output=True, text=True, env=env, timeout=300)


def main():
    ok = True
    for name, argv, expected in CASES:
        r = run(["--model", "happywan-prime", *argv])
        if r.returncode != 0:
            print(f"✗ {name}：脚本退出码 {r.returncode}\n{r.stderr}")
            ok = False
            continue
        got = json.loads(r.stdout)["body"]
        if got == expected:
            est = json.loads(r.stdout)["estimate"]
            print(f"✓ {name}  （预估 {est.get('estimated_cny')} 元，输入视频 {est['input_video_seconds']} 秒）")
        else:
            ok = False
            print(f"✗ {name}：请求体不一致\n 期望 {json.dumps(expected, ensure_ascii=False)}\n"
                  f" 实际 {json.dumps(got, ensure_ascii=False)}")

    # 套餐通道：地址固定、默认模型 happywan
    r = run(["--prompt", "测试"], channel="plan")
    v = json.loads(r.stdout)
    good = (v["endpoint"] == "https://token-plan.cn-beijing.maas.aliyuncs.com/api/v1/services/aigc/"
                             "video-generation/video-synthesis" and v["body"]["model"] == "happywan"
            and "payg_equivalent_cny" in v["estimate"])
    print(("✓" if good else "✗") + " 套餐通道地址和参照价")
    ok &= good

    with tempfile.TemporaryDirectory() as td:
        png = Path(td) / "frame.png"
        tiny_png(png)
        r = run(["--first-frame", str(png), "--prompt", "镜头推进"])
        good = r.returncode == 0
        if good:
            v = json.loads(r.stdout)
            url = v["body"]["input"]["media"][0]["url"]
            good = url.startswith("data:image/png;base64,") and "内嵌编码" in url and len(r.stdout) < 5000
        print(("✓" if good else "✗") + " 本地图片转内嵌编码，且试跑输出里不出现整段编码")
        ok &= good

        fake_video = Path(td) / "clip.mp4"
        fake_video.write_bytes(b"0" * 100)
        rejects = [
            ("首帧和参考图混用", ["--first-frame", FIRST, "--ref-image", R_GIRL, "--prompt", "x"]),
            ("延长带了参考图", ["--task", "extend", "--ref-video", EDIT_VIDEO, "--ref-image", R_GIRL]),
            ("时长 50 秒", ["--prompt", "x", "--duration", "50"]),
            ("时长 1 秒", ["--prompt", "x", "--duration", "1"]),
            ("编辑任务传了时长", ["--task", "edit", "--ref-video", EDIT_VIDEO, "--duration", "5"]),
            ("延长任务传了比例", ["--task", "extend", "--ref-video", EDIT_VIDEO, "--ratio", "16:9"]),
            ("本地视频", ["--task", "edit", "--ref-video", str(fake_video), "--prompt", "x"]),
            ("文生带了素材", ["--task", "t2v", "--first-frame", FIRST, "--prompt", "x"]),
            ("两张首帧", ["--first-frame", FIRST, "--first-frame", LAST]),
            ("什么都没给", []),
        ]
        for name, argv in rejects:
            r = run(argv)
            good = r.returncode != 0 and r.stdout.strip() == ""
            print(("✓" if good else "✗") + f" 拦下：{name}" + ("" if good else f"（退出码 {r.returncode}）"))
            ok &= good

    print("\n全部通过" if ok else "\n有失败")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()

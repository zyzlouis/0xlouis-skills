#!/usr/bin/env bash
# 《恐龙谷逃亡》：45 秒、720P、3:4、12 张参考图的参考生视频。
#
# 准备：在本目录下建 参考图/，放进 12 张图（文件名照下面）：
#   ref-1-person.png        图1：换成你自己的人物照片
#   ref-2-trex.png          图2：霸王龙
#   ref-3-valley.png        图3：山谷场景
#   ref-4-raptor.png ... ref-12-stegosaurus.png   图4～图12：各种恐龙（见 README）
#
# 不加 --yes 只试跑、报预估，不花钱。确认后在命令末尾加 --yes 再跑一次。
# 实测要等将近一小时：请放到后台运行；断了用 --resume <任务号> 接着取，不要重新提交。
set -euo pipefail
cd "$(dirname "$0")"

HAPPYWAN="${HAPPYWAN:-$HOME/.claude/skills/0xlouis-happywan/scripts/happywan.py}"
R=参考图

python3 "$HAPPYWAN" \
  --prompt "$(cat prompt.txt)" \
  --ref-image "$R/ref-1-person.png" --ref-image "$R/ref-2-trex.png" --ref-image "$R/ref-3-valley.png" \
  --ref-image "$R/ref-4-raptor.png" --ref-image "$R/ref-5-triceratops.png" --ref-image "$R/ref-6-ankylosaurus.png" \
  --ref-image "$R/ref-7-pterosaur.png" --ref-image "$R/ref-8-brachiosaurus.png" \
  --ref-image "$R/ref-9-pachycephalosaurus.png" --ref-image "$R/ref-10-parasaurolophus.png" \
  --ref-image "$R/ref-11-spinosaurus.png" --ref-image "$R/ref-12-stegosaurus.png" \
  --duration 45 --resolution 720P --ratio 3:4 \
  --output ./恐龙谷逃亡.mp4 \
  --max-wait 3600 \
  "$@"

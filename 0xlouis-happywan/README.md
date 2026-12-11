# 0xlouis-happywan

[English](README.en.md)

给 Agent（Claude Code、Codex 这类）用的 HappyWan 视频生成技能。直连阿里云百炼官方接口，用你自己的密钥，不经过任何转售商，不加价，不托管密钥。

> **非官方项目。** 与阿里云无关。接口和价格以阿里云官方文档为准。

## 和官方命令行 `bl` 的关系

阿里云百炼官方已经有命令行工具 `bl`（[modelstudioai/cli](https://github.com/modelstudioai/cli)），覆盖文本、图像、视频、语音、知识库、应用编排等全套能力，也支持 HappyWan。要百炼的全套能力，用官方的。

这个技能是更轻的单文件版本：只管 HappyWan 视频生成，一个 Python 脚本，只用标准库（Python 3.9+），不用装 Node，拷进技能目录就能用。

## 能做什么

- 五种任务：文生视频、图生视频（首帧、尾帧、首尾帧）、参考生视频（图、视频、音频参考）、视频编辑、视频延长
- **先报价再出片**：不加 `--yes` 只试跑，打印请求体和预估花费，不调接口、不花钱；技能要求 Agent 报价后等你确认
- **不重复扣费**：任务号一拿到就存盘，断了用 `--resume` 接着取；提交时网络中断不会自动重发
- **记账**：每条片的实际秒数和花费记到 `~/.happywan/ledger.jsonl`。账本里还会记提示词全文、参考素材的本地路径、调用时所在的目录，只存在你自己电脑上，不上传（详见“给 Agent 审计用”）
- 本地图片、音频自动转内嵌编码；按官方规则检查素材组合、时长、比例，不合规的在本地就拦下

## 实测情况

| 任务 | 状态 |
|---|---|
| 文生视频 | ✅ 真实跑通（订阅套餐，5 秒 480P、15 秒 480P） |
| 参考生视频 | ✅ 真实跑通（订阅套餐，多张本地参考图；最长一条 45 秒 720P、12 张参考图，用时 56 分 46 秒） |
| 图生视频（首帧、尾帧、首尾帧） | 没实测。请求体已和官方示例逐字核对 |
| 视频编辑 | 没实测。请求体已和官方示例逐字核对 |
| 视频延长 | 没实测。请求体已和官方示例逐字核对 |
| 按量付费通道 | 没实测（跑通的都走订阅套餐） |

实测用时（订阅套餐，从提交到取回）：

| 片子 | 用时 |
|---|---|
| 5 秒 480P 文生 | 3 分 19 秒 |
| 12～15 秒 480P（文生、参考生） | 5 分 40 秒 ～ 7 分 08 秒 |
| 45 秒 720P 参考生（12 张参考图） | **56 分 46 秒** |

长片要等将近一个小时，怎么等见“用法”。

## 安装

**Claude Code**：把整个 `0xlouis-happywan/` 目录拷到 `~/.claude/skills/` 下，新开会话即可。

```bash
git clone https://github.com/zyzlouis/0xlouis-skills.git
cp -r 0xlouis-skills/0xlouis-happywan ~/.claude/skills/
```

**其他 Agent**：让它读 `SKILL.md`，按里面的规矩和命令调用 `scripts/happywan.py`。

前提：在阿里云百炼控制台开通 HappyWan（Happy 系列模型需要单独开通，按地域开）。

## 配置密钥

两条官方通道，二选一，配成环境变量（写进 `~/.zshrc` 之类），**不要把密钥贴进对话**：

| | 订阅套餐（Token Plan） | 按量付费 |
|---|---|---|
| 环境变量 | `TOKEN_PLAN_API_KEY`（`sk-sp-` 开头） | `DASHSCOPE_API_KEY` + `HAPPYWAN_WORKSPACE_ID`（业务空间 ID） |
| 地址 | `token-plan.cn-beijing.maas.aliyuncs.com`，固定 | `{业务空间ID}.cn-beijing.maas.aliyuncs.com`（可用 `HAPPYWAN_REGION` 换地域） |
| 计费 | 扣套餐额度 | 按秒 |

有 `TOKEN_PLAN_API_KEY` 时默认走套餐，否则走按量付费，也可以用 `--channel plan|payg` 指定。套餐报错时脚本不会自动改走按量付费。

> ⚠️ **一个坑**：阿里云的 Token Plan 文档让把套餐密钥配成 `ANTHROPIC_AUTH_TOKEN`。那是给“把 Claude Code 接到阿里模型上”的人写的。如果你的 Claude Code 用的是 Anthropic 自己的账号，设了这个变量，登录就会被它盖掉。本脚本只读 `TOKEN_PLAN_API_KEY`，不读 `ANTHROPIC_AUTH_TOKEN`。

检查变量在不在（只说有没有，不打印值）：

```bash
python3 scripts/happywan.py --check
```

## 用法

平时直接跟 Agent 说“用 HappyWan 做一段……”就行。手动调用：

```bash
# 试跑：打印请求体和预估，不花钱
python3 scripts/happywan.py --prompt "雨夜霓虹街头，一只橘猫走过积水" --duration 5 --resolution 480P --ratio 9:16

# 确认后真提交（出片要几分钟到一小时，建议后台跑）
python3 scripts/happywan.py --prompt "雨夜霓虹街头，一只橘猫走过积水" --duration 5 --resolution 480P --ratio 9:16 --yes

# 参考生：提示词里用“图1”“图2”指代参考图
python3 scripts/happywan.py --ref-image ./cat.png --ref-image ./street.jpg --prompt "图1的猫走在图2的街上" --yes

# 断了接着取，不重新提交
python3 scripts/happywan.py --resume <任务号>
python3 scripts/happywan.py --pending
```

**等多久、怎么等**：脚本默认最多等 540 秒（避开 Agent 前台命令常见的 10 分钟上限），超时退出码 3，任务不丢，用 `--resume` 接着取。

- 短片（30 秒以下且 480P）：后台运行，加 `--max-wait 1800`。
- 长片（30 秒以上，或 720P 及以上）：后台运行，加 `--max-wait 3600`；或者 `--no-wait` 先拿任务号，过一阵再 `--resume <任务号>`。实测 `--max-wait 1800` 在 45 秒 720P 上会超时，要再续取一次。

完整参数：`python3 scripts/happywan.py --help`。几个默认值和接口不同，是故意的：分辨率默认 480P（接口默认是最贵的 1080P），时长默认 5 秒（接口默认 -1，由模型定，最长 45 秒）。

## 费用

按量付费，北京地域，元/秒（截至 2026-12-10，以官方为准）：

| 分辨率 | happywan 输入 / 输出 | happywan-prime 输入 / 输出 |
|---|---|---|
| 480P | 0.3 / 0.3 | 0.27 / 0.45 |
| 720P | 0.6 / 0.6 | 0.54 / 0.9 |
| 1080P | 1.2 / 1.2 | 1.08 / 1.8 |

输入视频（参考、编辑、延长时传的视频）和输出视频都按秒收费，单价由输出分辨率决定。没有免费额度，失败不收费。

订阅套餐：官方没写一秒扣多少。实测一个样本：5 秒 480P 文生扣了 961.54 额度，占比取决于你订的档位。视频很吃额度。

## 示例

[examples/恐龙谷逃亡](examples/恐龙谷逃亡/)：一条 45 秒、720P、一镜到底的参考生视频。附提示词原文和提交参数（15 拍、12 张参考图）。

## 给 Agent 审计用

建议用之前先让你自己的 Agent 审一遍代码。下面是这个技能的全部对外行为，代码在 `scripts/happywan.py`，一个文件。

**会访问哪些地址**

- 订阅套餐：`https://token-plan.cn-beijing.maas.aliyuncs.com/api/v1`（提交任务、查询任务），请求头带密钥。
- 按量付费：`https://{业务空间ID}.{地域}.maas.aliyuncs.com/api/v1`（同上），请求头带密钥。
- 接口返回的成片地址（开了 `--return-last-frame` 时还有尾帧图地址）：下载时不带密钥。
- 你自己传入的参考视频、参考音频网址：只在本机装了 `ffprobe` 时由它读取，用来量时长，不带密钥。

除此之外没有任何网络访问：不统计、不上报、不检查更新。

**外部命令**

只有可选的 `ffprobe`，用来量参考视频、音频的时长（用于预估花费和检查时长限制）。没装就跳过，预估里会注明。

**会写哪些文件**

- `~/.happywan/tasks/<任务号>.json`：提交成功后立刻写；取回后移到 `~/.happywan/tasks/done/`。
- `~/.happywan/ledger.jsonl`：账本，每条片一行。
- 输出的视频：`--output` 指定的位置，默认当前目录。下载中途有 `.part` 临时文件；开了尾帧时另存一张 jpg。

任务档案和账本里会记：提示词全文、参考素材的本地路径或网址（不含图片内容本身）、参数、调用时所在的目录、实际秒数和花费。只存在本机。不记密钥，不记业务空间 ID。

**不会做什么**

- 不打印密钥（试跑时请求头显示为 `<已隐藏>`），不把密钥写进任何文件。
- 密钥只从环境变量读：`TOKEN_PLAN_API_KEY`，或 `DASHSCOPE_API_KEY` 加 `HAPPYWAN_WORKSPACE_ID`。不读 `ANTHROPIC_AUTH_TOKEN`。
- 本地图片、音频只会编码进发给上面阿里云接口的请求里，不传到阿里云以外的地方。
- 不加 `--yes` 不调用付费接口。提交时网络中断不自动重发。
- 只用 Python 标准库，不装依赖，没有 `eval`/`exec`，不执行下载来的任何东西。

**审计提示词**（可以直接复制给你的 Agent）：

```text
请审计 0xlouis-skills 仓库里的 0xlouis-happywan 技能，我准备在本机用它。重点读 0xlouis-happywan/scripts/happywan.py 和 SKILL.md，逐条核实并给出代码行号：
1. 所有网络请求发往哪些地址？哪些带了密钥？除了阿里云百炼接口、下载接口返回的成片、以及用 ffprobe 读取我自己传入的素材地址，还有没有别的网络访问？
2. 密钥从哪里读？会不会被打印、写进文件或日志？
3. 会执行哪些外部命令？会读写哪些文件和目录？
4. 有没有第三方依赖、eval/exec、下载后执行之类的行为？
5. 不加 --yes 时是否确实不会调用付费接口？有没有可能重复提交、重复扣费？
6. 账本和任务档案里记录了哪些内容？
最后对照 README 里“给 Agent 审计用”一节，说明它的说法和代码是否一致，列出不一致的地方。
```

## 测试

```bash
python3 tests/check_official_bodies.py
```

不调接口、不花钱：在试跑模式下生成官方文档里七个示例的请求体，逐字比对；再检查十种不合规的组合会被拦下。

## 作者

**0xLouis**

- 视频号：0xLouis
- GitHub：[zyzlouis](https://github.com/zyzlouis)

有问题和建议欢迎提 Issue。

## 许可证

MIT，见仓库根目录 [LICENSE](../LICENSE)。

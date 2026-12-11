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
- **记账**：每条片的实际秒数和花费记到 `~/.happywan/ledger.jsonl`
- 本地图片、音频自动转内嵌编码；按官方规则检查素材组合、时长、比例，不合规的在本地就拦下

## 实测情况

| 任务 | 状态 |
|---|---|
| 文生视频 | ✅ 真实跑通（订阅套餐，5 秒 480P、15 秒 480P） |
| 参考生视频 | ✅ 真实跑通（订阅套餐，多张本地参考图；最长一条 45 秒 720P） |
| 图生视频（首帧、尾帧、首尾帧） | 没实测。请求体已和官方示例逐字核对 |
| 视频编辑 | 没实测。请求体已和官方示例逐字核对 |
| 视频延长 | 没实测。请求体已和官方示例逐字核对 |
| 按量付费通道 | 没实测（跑通的都走订阅套餐） |

一条 5 秒 480P 文生视频，从提交到出片约 3 分钟。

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

# 确认后真提交（出片要几分钟，建议后台跑或加 --no-wait）
python3 scripts/happywan.py --prompt "雨夜霓虹街头，一只橘猫走过积水" --duration 5 --resolution 480P --ratio 9:16 --yes

# 参考生：提示词里用“图1”“图2”指代参考图
python3 scripts/happywan.py --ref-image ./cat.png --ref-image ./street.jpg --prompt "图1的猫走在图2的街上" --yes

# 断了接着取，不重新提交
python3 scripts/happywan.py --resume <任务号>
python3 scripts/happywan.py --pending
```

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

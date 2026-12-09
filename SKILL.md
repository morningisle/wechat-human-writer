---
name: wechat-human-writer
description: |
  公众号写作发布一条龙（人味版）。把 wechat-publisher 的调研、结构、排版、发布，human-writing 的活人感写作，以及 Agnes 的图片/视频生成封装在一起。
  当用户说“写一篇公众号”“发到草稿箱”“用 agnes 生成封面/配图/视频”“用活人感写作改稿”时使用。
  也适合一键安装给不熟悉电脑的人使用。
---

# 公众号写作发布（人味版）

一套自包含的公众号工作流，三个能力层：

| 层 | 负责 | 位置 |
|---|---|---|
| 流程层 | brief、研究、结构、排版、保真、发布 | `vendor/wechat-publisher/` |
| 文风层 | 材料门槛、初稿写法、硬禁令、改稿清单 | `vendor/human-writing/` |
| 媒体层 | Agnes 文生图、图生图、文生视频 | `vendor/agnes/` |

统一入口是 `scripts/run.py`。所有路径都相对于本 skill 根目录。

## 安装

给不熟悉电脑的人，优先用一键安装。

- Windows：解压后双击 `scripts\install.bat`
- macOS / Linux：`bash scripts/install.sh`

安装脚本会做四件事：

1. 检查 Python，缺依赖就装 `requests`、`pyyaml`
2. 把整个包复制到 `~/.qoder/skills/wechat-human-writer`；如果本机有 `~/.claude/skills` 或 `~/.codex/skills`，也各复制一份
3. 问你要 Agnes Key、公众号 AppID、公众号 AppSecret、作者名，写进本地配置
4. 跑一次自检，检查微信 token 和 Agnes 模型

已经装过时，脚本不会覆盖已有配置，只补缺失的文件。

## 自检

```bash
python scripts/run.py selfcheck
```

它会检查：

- 三个 vendor 目录是否完整
- `vendor/wechat-publisher/wechat-publisher.yaml` 是否能读到账号
- 微信 access_token 是否能拿到（AppSecret 和 IP 白名单）
- `vendor/agnes/config.json` 是否能通过鉴权、两个模型是否可见
- human-writing 的 `check_prose.py` 是否可用

任何一项失败，脚本会打印具体原因。

## 工作流

完整的七阶段流程以 `vendor/wechat-publisher/SKILL.md` 为准。本文件只规定三套能力怎么接。

### 1. 选题、研究、结构

按 wechat-publisher 阶段一、阶段二执行：

- 先写 `brief.md`，补齐 materials、focus、stance、结构规划。
- 研究结果写进同目录的 `research.md`，每条材料标来源。
- 材料不够时，human-writing 会要求先研究、追问或缩短，这篇也一样。

### 2. 初稿（关键接点）

```bash
python scripts/run.py write-context --brief <dir>/brief.md --account main
```

命令输出一份 JSON，其中：

- `materials` / `focus` / `stance` / `voice` / `outline` 来自 wechat-publisher
- 额外的 `prose_layer` 是 human-writing 的文风层：
  - `lite` 是蒸馏版，直接贴给写作 pass
  - `references.forum_prose` 是公众号/知乎/论坛写法
  - `references.reality` 是真人、数据、新闻、亲历的边界
  - `references.revision` 留到初稿之后

把这份 JSON 交给**不继承主对话的写作 pass**，用这类任务说明：

> 根据 JSON 写一篇公众号初稿。先读 `prose_layer.lite`；公众号题材再读 `prose_layer.references.forum_prose`，现实题材加 `reality`。账号 voice 和本人样本优先，human-writing 的硬禁令优先。图位仍按 `images/01-xxx.png` 顺序写，图注写画面和出处。排版标记、摘要格式按 wechat-publisher。只输出 Markdown 初稿，不输出写作过程。

### 3. 改稿

先跑 human-writing 的硬规则：

```bash
python scripts/run.py check-prose <dir>/article.md
```

它查冒号、破折号、翻案腔、黑话、名词化、模型路标等。失败就改到清零。

再跑 wechat-publisher 的改稿链：

```bash
cd vendor/wechat-publisher
python scripts/ai_score.py ../<dir>/article.md --advisory --brief ../<dir>/brief.md --account main
python scripts/fidelity_check.py ../<dir>/article.draft.md ../<dir>/article.md --research ../<dir>/research.md --brief ../<dir>/brief.md
python scripts/fingerprint.py ../<dir>/article.md --account main
```

发布时 wechat-publisher 仍会跑自己的预检和 humanize_log 覆盖检查，这一步不能省。

### 4. 配图 / 视频

```bash
python scripts/run.py image \
  --prompt "文章配图提示词" \
  --size 2K --ratio 16:9 --out <dir>/images/01-cover.png

python scripts/run.py video \
  --prompt "5 秒视频描述" --seconds 5 --mode text --aspect-ratio 16:9 \
  --out <dir>/images/clip.mp4
```

`image` / `video` 后面的参数原样交给 Agnes CLI，支持的参数见 `vendor/agnes/SKILL.md`。
Key 从 `vendor/agnes/config.json` 或环境变量 `AGNES_API_KEY` 读取，不写死在脚本里。

### 5. 发布

```bash
python scripts/run.py publish \
  --account main \
  --input <dir>/article.md \
  --cover <dir>/images/01-cover.png \
  --title "标题" --digest "摘要"
```

`publish` 会把 `--input`、`--cover` 等路径转成绝对路径，再调用 wechat-publisher。
默认只发草稿箱，不群发。

## 三套规则冲突时

按这个顺序：

1. 用户明确要求 > 账号本人样本 / 用户改稿记录 > human-writing 通用文风
2. 事实和来源 > 文风；没有出处的亲历、数字、引语，补来源或删掉
3. human-writing 的硬禁令 > wechat-publisher 的风格建议
4. 图位、排版标记、摘要格式、发布硬门 > human-writing（它不管这些）
5. 发布硬门（禁用词、同形字、缺图、出处）永远以 wechat-publisher 为准

## 常用命令

```bash
python scripts/run.py selfcheck
python scripts/run.py write-context --brief <dir>/brief.md --account main
python scripts/run.py check-prose <dir>/article.md
python scripts/run.py image --prompt "..." --out <dir>/images/01.png
python scripts/run.py video --prompt "..." --seconds 5 --out <dir>/images/clip.mp4
python scripts/run.py publish --print-command --input <dir>/article.md --cover <dir>/images/01.png
python scripts/run.py publish --account main --input <dir>/article.md --cover <dir>/images/01.png --title "..." --digest "..."
```

## 配置位置

- 公众号：`vendor/wechat-publisher/wechat-publisher.yaml`
- Agnes：`vendor/agnes/config.json`
- 两个文件都只在本地，不要提交到 git，也不要发给别人。

## 版本

- wechat-publisher：见 `vendor/wechat-publisher/README.md` 与上游仓库
- human-writing：见 `vendor/human-writing/VERSION`
- Agnes：见 `vendor/agnes/SKILL.md`

## 安全

- AppSecret、Agnes Key 都是密码。安装时输入，不要截图，不要发群。
- 发布只到草稿箱，群发由人在公众号后台确认。
- 公众号需要开发者权限；个人订阅号不一定有草稿箱接口权限。
- 本项目只做本地编排，不收集和上传你的密钥。
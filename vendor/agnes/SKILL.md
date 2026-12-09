---
name: agnes
description: |
  用 Agnes AI 官方 API 生成图片或视频：agnes-image-2.5-flash / agnes-video-2.5-flash。
  当用户说“用 agnes 生成…”“用 agnes 画…”“用 agnes 做个视频/动画”，或需要生成配图、封面、海报、插画、短视频时使用。
  零第三方依赖（只用 Python 标准库），直连 https://apihub.agnes-ai.com，不使用自定义模型入口或中转。
---

# Agnes 图片 / 视频

直连官方端点，不经过任何自定义模型网关：

- 图片：`POST https://apihub.agnes-ai.com/v1/images/generations`，模型 `agnes-image-2.5-flash`
- 视频：`POST https://apihub.agnes-ai.com/v1/videos`，模型 `agnes-video-2.5-flash`
- 查询：`GET https://apihub.agnes-ai.com/agnesapi?video_id=...&model_name=agnes-video-2.5-flash`

官方文档：https://agnes-ai.com/zh-Hans/docs/agnes-image-25-flash 、
https://agnes-ai.com/zh-Hans/docs/agnes-video-25-flash

## 文件

| 路径 | 说明 |
|---|---|
| `scripts/agnes.py` | 零依赖 CLI（urllib + 标准库） |
| `config.json` | 本地 key 与默认模型；不要提交到 git |
| `config.example.json` | 配置模板 |

Key 读取顺序：`--api-key-file` > 环境变量 `AGNES_API_KEY` > `config.json` 的 `api_key`。脚本里没有写死任何密钥。

## 自检

```bash
python scripts/agnes.py check
python scripts/agnes.py check --live-image          # 真实生成 1K 测试图
python scripts/agnes.py check --live-video          # 真实生成 4 秒测试视频
```

`check` 会打印 Base URL、脱敏 key、两个模型是否可见。

## 图片

```bash
# 文生图
python scripts/agnes.py image \
  --prompt "一只戴耳机写代码的橘猫，扁平插画，浅蓝色背景" \
  --size 1K --ratio 1:1 --out ./out/cat.png

# 公众号封面（2K + 21:9，最接近微信封面 2.35:1）
python scripts/agnes.py image \
  --prompt "AI 与效率工具主题的手绘信息图封面，标题留白" \
  --size 2K --ratio 21:9 --out ./cover.png

# 图生图（本地参考图自动转 Data URI）
python scripts/agnes.py image \
  --prompt "改成赛博朋克夜景，保留原始构图和相机角度" \
  --ref ./input.png --size 1K --ratio 16:9 --out ./edited.png

# 多图合成
python scripts/agnes.py image \
  --prompt "第一张图作为主角，第二张图作为产品参考，生成电影级海报" \
  --ref-url https://example.com/person.png \
  --ref-url https://example.com/product.png \
  --size 2K --ratio 3:4 --out ./poster.png

# 只看请求体
python scripts/agnes.py image --prompt test --out ./x.png --dry-run
```

参数：`--prompt` / `--prompt-file`、`--size`（`1K/2K/3K/4K` 或 `WxH`）、`--ratio`、`--ref`（本地，可重复）、`--ref-url`、`--b64`、`--json`、`--dry-run`。

比例：`1:1` `3:4` `4:3` `16:9` `9:16` `2:3` `3:2` `21:9`。

## 视频

异步任务：创建后脚本自动轮询，完成后下载到本地。

```bash
# 文生视频（4-12 秒，固定 720P）
python scripts/agnes.py video \
  --prompt "雨后的未来城市街道，霓虹倒映在地面，银色跑车缓慢驶过，电影级运镜" \
  --seconds 5 --mode text --aspect-ratio 16:9 --out ./out/city.mp4

# 首尾帧控制
python scripts/agnes.py video \
  --prompt "人物从首帧姿态自然转身走向窗边，镜头缓慢推进" \
  --seconds 5 --mode keyframe \
  --first-frame ./first.png --last-frame ./last.png \
  --out ./out/turn.mp4

# 图片/音频参考（Flash：图片最多 5 张，音频最多 3 段）
python scripts/agnes.py video \
  --prompt "以 <Picture 1> 中的角色和风格为参考，角色在花田中奔跑" \
  --seconds 5 --mode reference --ref-image https://example.com/char.png \
  --out ./out/run.mp4
```

参数：

- `--mode`：`text` / `keyframe` / `reference`
- `--seconds`：字符串或整数，4–12
- `--size`：Flash 固定 `720P`（脚本已固定）
- `--aspect-ratio`：`21:9` `16:9` `4:3` `1:1` `3:4` `9:16`
- `--first-frame` / `--last-frame`：keyframe 模式，URL 或本地图片
- `--ref-image` / `--ref-audio`：reference 模式，URL 或本地文件
- `--poll-interval` 默认 5 秒，`--poll-timeout` 默认 900 秒
- `--video-id`：不创建新任务，直接查询并下载已有任务（中断后可续查）

视频队列偶尔会满，接口返回 `503 video_queue_full`；状态查询也可能返回 `429 too many video status queries`，脚本都会自动退避重试。

真人生成的视频通常需要几十秒到几分钟，建议用后台任务跑。

## 与 wechat-publisher 集成

`wechat-publisher/scripts/generate_image.py` 已把 `agnes-image` 生成器指向本 skill：

```bash
cd wechat-publisher
python scripts/generate_image.py --account main --generator agnes-image \
  --prompt "文章配图提示词" --image assets/images/fig-1.png \
  --size 2K --ar 16:9
```

或在 `wechat-publisher.yaml` 里设置 `image_generation.generator: "agnes-image"`。
找不到 CLI 时用 `AGNES_IMAGE_CLI` 指定 `agnes.py` 的绝对路径。

## 错误处理

| HTTP | 含义 | 处理 |
|---|---|---|
| 401 | key 无效/过期 | 重新复制或生成 key |
| 402 | 余额/配额不足 | 检查账户套餐 |
| 403 | 无权访问模型 | 确认 key 所属账户权限 |
| 413 | 请求体过大 | 参考图改用公网 URL |
| 422 | 参数不合法 | 检查 size/ratio/时长/参考文件 |
| 503 | 视频队列满 | 脚本自动重试，稍后再试 |

## 注意

- 当前图片和视频处于官方“天使用户体验价”阶段（限时免费），以后是否收费以官网为准。
- key 只放在本地 `config.json` 或环境变量，不要写进文章、日志、git。
- 脚本不会打印完整 key。
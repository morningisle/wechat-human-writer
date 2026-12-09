# 公众号写作发布（人味版）

把三件事装进一个包：

- **写**：wechat-publisher 的调研、结构、排版、发布流程
- **像人写的**：human-writing 的活人感写作和改稿规则
- **配图**：Agnes 的文生图、图生图、文生视频

装好以后，对 AI 助手说一句话就能用。

## 你需要准备

1. 一台 Windows 或 macOS/Linux 电脑
2. 一个公众号，能在后台拿到 AppID 和 AppSecret
3. 一个 Agnes API Key（目前生图、生视频免费，以后以官网为准）
4. 一个能操作电脑的 AI 编程助手：Qoder、Claude Code、Codex 任选一个

## Windows 一键安装

1. 解压这个文件夹
2. 双击 `scripts\install.bat`
3. 按提示粘贴 Agnes Key、公众号 AppID、公众号 AppSecret、作者名
4. 看到“自检通过”就好了

脚本会自己检查 Python、安装依赖、把 skill 复制到 `%USERPROFILE%\.qoder\skills\wechat-human-writer`。如果本机有 Claude Code 或 Codex 的 skills 目录，也会各复制一份。

没有 Python 的话，脚本会打开 python.org。安装时勾选 **Add Python to PATH**，装完再双击一次 `install.bat`。

## macOS / Linux

```bash
bash scripts/install.sh
```

## 装好以后怎么用

新开一个 AI 助手会话，直接说：

> 用公众号写作发布，写一篇关于“普通人怎么用 AI 整理照片”的公众号文章，写完发到草稿箱。

或者分开说：

> 用 agnes 生成一张封面，主题是 AI 整理照片，暖色调，2K，21:9。
>
> 把这篇 Markdown 发到公众号草稿箱，标题用“……”，摘要用“……”。

文章只进草稿箱，最后群发还是你自己在公众号后台点。

## 配置在哪

- 公众号：`vendor/wechat-publisher/wechat-publisher.yaml`
- Agnes：`vendor/agnes/config.json`

两个文件都只放在本地。不要发群，不要提交到 git。

## 常见问题

**自检提示 40125 invalid appsecret**

AppSecret 填错了。去公众号后台“设置与开发 → 基本配置”重置一次，重新运行安装脚本。

**自检提示 40164 / IP 不在白名单**

把电脑的公网 IP 加进公众号后台的 IP 白名单。公网 IP 可以在浏览器打开 ifconfig.me 查看。换网络后要重新加。

**Agnes 提示 401 无效的令牌**

Key 复制不完整或已失效。去 Agnes 控制台“设置 → API 密钥”重新创建一个。

**AI 说找不到 skill**

重启 AI 助手，或者新开一个会话。Skill 在会话启动时加载。

**发布时提示缺少 humanize_log**

wechat-publisher 要求一份人工审校记录。按它给的命令生成模板，逐条填“保留”和理由，再发布。

## 更新

重新下载新版本，解压后双击 `install.bat`。脚本会保留已有配置。

## 卸载

删除 `%USERPROFILE%\.qoder\skills\wechat-human-writer`（以及 Claude Code / Codex 目录下的同名文件夹）。

## 来源与许可

- [wechat-publisher](https://github.com/jiji262/wechat-publisher)（上游仓库未附许可证，保留原作者署名）
- [human-writing](https://github.com/KKKKhazix/human-writing)，MIT
- Agnes Image / Video 官方 API，文档见 https://agnes-ai.com/zh-Hans/docs

本包的编排脚本和安装器使用 MIT 许可，见 `LICENSE`。第三方组件的许可见 `THIRD_PARTY_NOTICES.md`。
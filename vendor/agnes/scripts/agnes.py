#!/usr/bin/env python3
"""Agnes AI 官方 API 客户端：图片 + 视频，零第三方依赖。

直接调用官方端点：
  POST /v1/images/generations   (agnes-image-2.5-flash)
  POST /v1/videos               (agnes-video-2.5-flash)
  GET  /agnesapi?video_id=...   (查询视频任务)

Key 读取顺序：--api-key-file > AGNES_API_KEY > config.json。脚本内不写死任何密钥。
"""

from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SKILL_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = SKILL_DIR / "config.json"
DEFAULT_BASE_URL = "https://apihub.agnes-ai.com/v1"
DEFAULT_IMAGE_MODEL = "agnes-image-2.5-flash"
DEFAULT_VIDEO_MODEL = "agnes-video-2.5-flash"
IMAGE_SIZE_TIERS = {"1K", "2K", "3K", "4K"}
IMAGE_RATIOS = {"1:1", "3:4", "4:3", "16:9", "9:16", "2:3", "3:2", "21:9"}
VIDEO_RATIOS = {"21:9", "16:9", "4:3", "1:1", "3:4", "9:16"}
VIDEO_MODES = {"text", "keyframe", "reference"}


class AgnesError(Exception):
    """可读的错误，直接展示给用户。"""


def _utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _mask_key(key: str) -> str:
    if len(key) <= 10:
        return "***"
    return f"{key[:3]}***{key[-4:]}"


def _load_config(path: Optional[str]) -> Dict[str, Any]:
    candidate = Path(path).expanduser() if path else Path(
        os.environ.get("AGNES_CONFIG", CONFIG_FILE)
    )
    if not candidate.is_file():
        return {}
    try:
        data = json.loads(candidate.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AgnesError(f"读取配置失败 {candidate}: {exc}") from exc
    if not isinstance(data, dict):
        raise AgnesError(f"配置文件必须是 JSON 对象: {candidate}")
    return data


def _resolve_key(config: Dict[str, Any], key_file: Optional[str]) -> str:
    if key_file:
        path = Path(key_file).expanduser()
        if not path.is_file():
            raise AgnesError(f"--api-key-file 不存在: {path}")
        return path.read_text(encoding="utf-8").strip()
    env_key = os.environ.get("AGNES_API_KEY", "").strip()
    if env_key:
        return env_key
    key = str(config.get("api_key", "")).strip()
    if not key:
        raise AgnesError(
            "未找到 API key。设置环境变量 AGNES_API_KEY，"
            f"或写入 {CONFIG_FILE} 的 api_key 字段。"
        )
    return key


def _endpoints(base_url: Optional[str], config: Dict[str, Any]) -> Tuple[str, str]:
    base = (
        base_url
        or os.environ.get("AGNES_BASE_URL", "").strip()
        or str(config.get("base_url") or DEFAULT_BASE_URL)
    ).rstrip("/")
    if base.endswith("/v1"):
        return base, base[:-3]
    return base + "/v1", base


def _read_prompt(prompt: Optional[str], files: Optional[List[str]]) -> str:
    parts: List[str] = []
    if prompt and prompt.strip():
        parts.append(prompt.strip())
    for name in files or []:
        path = Path(name).expanduser()
        if not path.is_file():
            raise AgnesError(f"--prompt-file 不存在: {path}")
        parts.append(path.read_text(encoding="utf-8").strip())
    text = "\n\n".join(p for p in parts if p)
    if not text:
        raise AgnesError("缺少 prompt：用 --prompt 或 --prompt-file 提供。")
    return text


def _data_uri(path_text: str, kind: str = "image") -> str:
    path = Path(path_text).expanduser()
    if not path.is_file():
        raise AgnesError(f"本地参考文件不存在: {path}")
    mime, _ = mimetypes.guess_type(path.name)
    allowed = {"image/png", "image/jpeg", "image/webp"} if kind == "image" else {
        "audio/mpeg", "audio/mp3", "audio/wav", "audio/x-wav", "audio/mp4"
    }
    if mime not in allowed:
        raise AgnesError(f"不支持的 {kind} 格式: {path.suffix}")
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _media_value(value: str, kind: str = "image") -> str:
    if value.startswith(("http://", "https://", "data:")):
        return value
    return _data_uri(value, kind)


def _normalize_image_size(size: str) -> str:
    value = size.strip()
    if value.upper() in IMAGE_SIZE_TIERS:
        return value.upper()
    if re.fullmatch(r"\d+x\d+", value):
        return value
    raise AgnesError(f"size 只支持 1K/2K/3K/4K 或 WxH；收到 {size}")


def _validate_ratio(ratio: Optional[str], allowed: set, label: str) -> Optional[str]:
    if ratio is None:
        return None
    if ratio not in allowed:
        raise AgnesError(f"{label} 只支持 {', '.join(sorted(allowed))}；收到 {ratio}")
    return ratio


def _parse_error(raw: bytes) -> str:
    text = raw.decode("utf-8", errors="replace")
    try:
        body = json.loads(text)
    except json.JSONDecodeError:
        return text[:300]
    if isinstance(body, dict):
        message = body.get("message") or body.get("detail") or body.get("error")
        if isinstance(body.get("error"), dict):
            message = body["error"].get("message") or message
        code = body.get("code")
        if code and message:
            return f"{code}: {message}"
        if message:
            return str(message)
    return text[:300]


def _http_json(
    method: str,
    url: str,
    api_key: str,
    payload: Optional[Dict[str, Any]] = None,
    timeout: int = 360,
    retries: int = 2,
) -> Dict[str, Any]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    last_error: Optional[str] = None

    for attempt in range(retries + 1):
        request = urllib.request.Request(url, data=data, method=method)
        request.add_header("Authorization", f"Bearer {api_key}")
        request.add_header("Accept", "application/json")
        if data is not None:
            request.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            detail = _parse_error(raw)
            last_error = f"HTTP {exc.code}: {detail}"
            if exc.code in {429, 500, 502, 503, 504} and attempt < retries:
                wait = 15 if exc.code == 429 else 12 if exc.code == 503 else 2 ** (attempt + 1)
                print(f"[重试] {last_error}；{wait}s 后重试", file=sys.stderr)
                time.sleep(wait)
                continue
            hint = {
                401: "API key 无效或已过期",
                402: "余额或配额不足",
                403: "当前 key 无权访问该模型",
                404: "端点或模型名不正确",
                413: "请求体过大，参考图请改用公网 URL",
                422: "参数不符合要求，检查 size/ratio/时长",
            }.get(exc.code)
            raise AgnesError(f"{last_error}（{hint}）" if hint else last_error) from exc
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as exc:
            last_error = f"网络错误: {exc}"
            if attempt < retries:
                wait = 2 ** (attempt + 1)
                print(f"[重试] {last_error}；{wait}s 后重试", file=sys.stderr)
                time.sleep(wait)
                continue
            raise AgnesError(last_error) from exc

    raise AgnesError(last_error or "请求失败")


def _download(url: str, out: Path, timeout: int = 360) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            content = response.read()
    except (urllib.error.URLError, urllib.error.HTTPError, socket.timeout) as exc:
        raise AgnesError(f"下载结果失败: {exc}") from exc
    if not content:
        raise AgnesError("下载到的文件为空")
    out.write_bytes(content)
    return out


def _save_image_response(response: Dict[str, Any], out: Path, timeout: int) -> Path:
    items = response.get("data") or []
    if not items or not isinstance(items[0], dict):
        raise AgnesError(f"响应里没有 data[0]: {str(response)[:300]}")
    item = items[0]
    if item.get("b64_json"):
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(base64.b64decode(item["b64_json"]))
        return out
    if item.get("url"):
        return _download(item["url"], out, timeout)
    raise AgnesError("响应里既没有 url 也没有 b64_json")


def generate_image(
    *,
    config: Dict[str, Any],
    api_key: str,
    api_base: str,
    prompt: str,
    out: Path,
    size: str = "1K",
    ratio: Optional[str] = None,
    model: Optional[str] = None,
    refs: Optional[List[str]] = None,
    b64: bool = False,
    timeout: int = 360,
    retries: int = 2,
    dry_run: bool = False,
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "model": model or str(config.get("image_model") or DEFAULT_IMAGE_MODEL),
        "prompt": prompt,
        "size": _normalize_image_size(size),
    }
    if ratio:
        payload["ratio"] = _validate_ratio(ratio, IMAGE_RATIOS, "ratio")

    extra: Dict[str, Any] = {}
    if refs:
        extra["image"] = refs
        extra["response_format"] = "b64_json" if b64 else "url"
        payload["extra_body"] = extra
    elif b64:
        payload["return_base64"] = True
    else:
        payload["extra_body"] = {"response_format": "url"}

    if dry_run:
        return {"dryRun": True, "request": payload}

    started = time.time()
    response = _http_json(
        "POST", f"{api_base}/images/generations", api_key, payload, timeout, retries
    )
    saved = _save_image_response(response, out.expanduser(), timeout)
    return {
        "savedImage": str(saved.resolve()),
        "model": payload["model"],
        "size": payload["size"],
        "ratio": payload.get("ratio"),
        "seconds": round(time.time() - started, 1),
        "taskId": response.get("task_id"),
    }


def generate_video(
    *,
    config: Dict[str, Any],
    api_key: str,
    api_base: str,
    api_root: str,
    prompt: str,
    out: Path,
    model: Optional[str] = None,
    mode: str = "text",
    seconds: str = "5",
    aspect_ratio: str = "16:9",
    first_frame: Optional[str] = None,
    last_frame: Optional[str] = None,
    images: Optional[List[str]] = None,
    audios: Optional[List[str]] = None,
    video_id: Optional[str] = None,
    poll_interval: float = 5.0,
    poll_timeout: int = 900,
    timeout: int = 120,
    retries: int = 5,
    dry_run: bool = False,
) -> Dict[str, Any]:
    if mode not in VIDEO_MODES:
        raise AgnesError(f"mode 只支持 {', '.join(sorted(VIDEO_MODES))}")
    try:
        seconds_value = int(str(seconds))
    except ValueError as exc:
        raise AgnesError("seconds 必须是 4-12 的整数") from exc
    if not 4 <= seconds_value <= 12:
        raise AgnesError("seconds 必须在 4-12 之间")
    _validate_ratio(aspect_ratio, VIDEO_RATIOS, "aspect-ratio")

    video_model = model or str(config.get("video_model") or DEFAULT_VIDEO_MODEL)
    payload: Dict[str, Any] = {
        "model": video_model,
        "prompt": prompt,
        "mode": mode,
        "seconds": str(seconds_value),
        "size": "720P",
        "aspect_ratio": aspect_ratio,
    }

    if mode == "text":
        if first_frame or last_frame or images or audios:
            raise AgnesError("mode=text 不接受首尾帧、参考图或参考音频")
    elif mode == "keyframe":
        if not first_frame and not last_frame:
            raise AgnesError("mode=keyframe 至少需要 --first-frame 或 --last-frame")
        if images or audios:
            raise AgnesError("mode=keyframe 不接受参考图或参考音频")
        if first_frame:
            payload["first_frame"] = _media_value(first_frame)
        if last_frame:
            payload["last_frame"] = _media_value(last_frame)
    else:
        if not images and not audios:
            raise AgnesError("mode=reference 至少需要 --ref-image 或 --ref-audio")
        if first_frame or last_frame:
            raise AgnesError("mode=reference 不接受首尾帧")
        if images:
            payload["images"] = [_media_value(v) for v in images][:5]
        if audios:
            payload["audios"] = [_media_value(v, "audio") for v in audios][:3]

    if dry_run:
        return {"dryRun": True, "request": payload}

    started = time.time()
    if video_id:
        print(f"继续查询已有任务: {video_id}", file=sys.stderr)
    else:
        created = _http_json(
            "POST", f"{api_base}/videos", api_key, payload, timeout, retries
        )
        video_id = created.get("video_id") or created.get("id") or created.get("task_id")
        if not video_id:
            raise AgnesError(f"创建任务成功但响应里没有 video_id: {str(created)[:300]}")
        print(f"任务已创建: {video_id}", file=sys.stderr)

    query = urllib.parse.urlencode({"video_id": video_id, "model_name": video_model})
    deadline = time.time() + poll_timeout
    last_status = None
    while time.time() < deadline:
        try:
            result = _http_json(
                "GET", f"{api_root}/agnesapi?{query}", api_key, None, timeout, retries=0
            )
        except AgnesError as exc:
            text = str(exc)
            if "HTTP 429" in text or "HTTP 5" in text:
                print(f"[等待] 状态查询暂时受限，稍后继续: {text}", file=sys.stderr)
                time.sleep(max(poll_interval, 10))
                continue
            raise
        status = result.get("status")
        progress = result.get("progress")
        if (status, progress) != last_status:
            print(f"[{status}] progress={progress}%", file=sys.stderr)
            last_status = (status, progress)
        if status == "completed":
            url = result.get("url")
            if not url:
                raise AgnesError("任务已完成，但响应里没有 url 字段")
            saved = _download(url, out.expanduser(), timeout)
            return {
                "savedVideo": str(saved.resolve()),
                "videoId": video_id,
                "model": video_model,
                "seconds": str(result.get("seconds") or payload["seconds"]),
                "size": str(result.get("size") or payload["size"]),
                "aspectRatio": aspect_ratio,
                "elapsedSeconds": round(time.time() - started, 1),
            }
        if status == "failed":
            error = result.get("error") or "未知错误"
            raise AgnesError(f"视频任务失败: {error}")
        time.sleep(poll_interval)

    raise AgnesError(f"轮询超时（{poll_timeout}s），最后状态: {last_status}")


def cmd_image(args: argparse.Namespace, config: Dict[str, Any], key: str, api_base: str) -> int:
    refs: List[str] = []
    for value in args.ref or []:
        refs.append(_media_value(value))
    refs.extend(args.ref_url or [])
    result = generate_image(
        config=config,
        api_key=key,
        api_base=api_base,
        prompt=_read_prompt(args.prompt, args.prompt_file),
        out=Path(args.out),
        size=args.size,
        ratio=args.ratio,
        model=args.model,
        refs=refs,
        b64=args.b64,
        timeout=args.timeout,
        retries=max(0, args.retries),
        dry_run=args.dry_run,
    )
    _print_result(result, args.json)
    return 0


def cmd_video(
    args: argparse.Namespace,
    config: Dict[str, Any],
    key: str,
    api_base: str,
    api_root: str,
) -> int:
    prompt = "" if args.video_id else _read_prompt(args.prompt, args.prompt_file)
    result = generate_video(
        config=config,
        api_key=key,
        api_base=api_base,
        api_root=api_root,
        prompt=prompt,
        out=Path(args.out),
        video_id=args.video_id,
        model=args.model,
        mode=args.mode,
        seconds=args.seconds,
        aspect_ratio=args.aspect_ratio,
        first_frame=args.first_frame,
        last_frame=args.last_frame,
        images=args.ref_image,
        audios=args.ref_audio,
        poll_interval=args.poll_interval,
        poll_timeout=args.poll_timeout,
        timeout=args.timeout,
        retries=max(0, args.retries),
        dry_run=args.dry_run,
    )
    _print_result(result, args.json)
    return 0


def cmd_check(args: argparse.Namespace, config: Dict[str, Any], key: str, api_base: str) -> int:
    print(f"base_url : {api_base}")
    print(f"api_key  : {_mask_key(key)}")
    print(f"image    : {config.get('image_model') or DEFAULT_IMAGE_MODEL}")
    print(f"video    : {config.get('video_model') or DEFAULT_VIDEO_MODEL}")

    models = _http_json("GET", f"{api_base}/models", key, None, timeout=30, retries=1)
    ids = [item.get("id") for item in models.get("data", []) if isinstance(item, dict)]
    image_ok = (config.get("image_model") or DEFAULT_IMAGE_MODEL) in ids
    video_ok = (config.get("video_model") or DEFAULT_VIDEO_MODEL) in ids
    print(f"models   : {len(ids)} 个可见，图片模型={'OK' if image_ok else '未在列表'}"
          f"，视频模型={'OK' if video_ok else '未在列表'}")

    if args.live_image:
        out = Path(args.out or (SKILL_DIR / "check-image.png"))
        result = generate_image(
            config=config, api_key=key, api_base=api_base,
            prompt="A minimal flat blue circle on white background",
            out=out, size="1K", ratio="1:1", timeout=args.timeout,
        )
        print(f"live image: {result['savedImage']}")

    if args.live_video:
        out = Path(args.out or (SKILL_DIR / "check-video.mp4"))
        result = generate_video(
            config=config, api_key=key, api_base=api_base,
            api_root=_endpoints(args.base_url, config)[1],
            prompt="一只橘猫坐在窗台上看雨，镜头缓慢推进，电影感光线",
            out=out, seconds="4", mode="text", aspect_ratio="16:9",
            poll_interval=args.poll_interval, poll_timeout=args.poll_timeout,
            timeout=args.timeout, retries=args.retries,
        )
        print(f"live video: {result['savedVideo']}")

    print("自检通过")
    return 0


def _print_result(result: Dict[str, Any], as_json: bool) -> None:
    if as_json or result.get("dryRun"):
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    for field in ("savedImage", "savedVideo"):
        if result.get(field):
            print(result[field])
            return
    print(json.dumps(result, ensure_ascii=False))


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", help=f"配置文件，默认 {CONFIG_FILE}")
    parser.add_argument("--base-url", help=f"默认 {DEFAULT_BASE_URL}")
    parser.add_argument("--api-key-file", help="从文件读取 key")
    parser.add_argument("--timeout", type=int, help="单次 HTTP 超时秒数，默认 360")
    parser.add_argument("--retries", type=int, default=2, help="网络/5xx 重试次数，默认 2")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--dry-run", action="store_true", help="只打印请求体，不调用 API")


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    _add_common(common)

    parser = argparse.ArgumentParser(
        description="Agnes AI 图片/视频生成（零依赖，直连官方 API）"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    image = sub.add_parser("image", parents=[common], help="生成/编辑图片")
    image.add_argument("-p", "--prompt")
    image.add_argument("--prompt-file", action="append")
    image.add_argument("-o", "--out", required=True)
    image.add_argument("--model")
    image.add_argument("--size", default="1K")
    image.add_argument("--ratio")
    image.add_argument("--ref", action="append", help="本地参考图，可重复")
    image.add_argument("--ref-url", action="append", help="公网参考图 URL，可重复")
    image.add_argument("--b64", action="store_true")
    image.set_defaults(func=cmd_image)

    video = sub.add_parser("video", parents=[common], help="生成视频（异步任务）")
    video.add_argument("-p", "--prompt")
    video.add_argument("--prompt-file", action="append")
    video.add_argument("-o", "--out", required=True)
    video.add_argument("--model")
    video.add_argument("--mode", default="text", choices=sorted(VIDEO_MODES))
    video.add_argument("--seconds", default="5", help="4-12，默认 5")
    video.add_argument("--aspect-ratio", default="16:9", choices=sorted(VIDEO_RATIOS))
    video.add_argument("--first-frame", help="keyframe 模式首帧，URL 或本地图片")
    video.add_argument("--last-frame", help="keyframe 模式尾帧，URL 或本地图片")
    video.add_argument("--ref-image", action="append", help="reference 模式参考图，最多 5 张")
    video.add_argument("--ref-audio", action="append", help="reference 模式参考音频，最多 3 段")
    video.add_argument("--video-id", help="不创建新任务，直接查询并下载已有任务")
    video.add_argument("--poll-interval", type=float, default=5.0)
    video.add_argument("--poll-timeout", type=int, default=900)
    video.set_defaults(func=cmd_video, retries=5)

    check = sub.add_parser("check", parents=[common], help="配置/鉴权自检")
    check.add_argument("--live-image", action="store_true", help="真实生成一张 1K 图")
    check.add_argument("--live-video", action="store_true", help="真实生成一段 4 秒视频")
    check.add_argument("--out", help="自检输出路径")
    check.add_argument("--poll-interval", type=float, default=5.0)
    check.add_argument("--poll-timeout", type=int, default=900)
    check.set_defaults(func=cmd_check, retries=5)

    return parser


def main(argv: List[str]) -> int:
    _utf8_stdio()
    args = build_parser().parse_args(argv)
    try:
        config = _load_config(args.config)
        key = _resolve_key(config, args.api_key_file)
        api_base, api_root = _endpoints(args.base_url, config)
        args.timeout = args.timeout or int(config.get("timeout") or 360)
        if args.command == "video":
            return args.func(args, config, key, api_base, api_root)
        return args.func(args, config, key, api_base)
    except AgnesError as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
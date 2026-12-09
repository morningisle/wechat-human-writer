#!/usr/bin/env python3
"""公众号写作发布（人味版）统一入口。

把 wechat-publisher、human-writing、agnes 三套能力收在一个包里：
  selfcheck       检查 Python / 配置 / 微信 token / Agnes 模型
  write-context   组装写作 JSON，并附上 human-writing 的文风层
  image           用 Agnes 生成图片
  video           用 Agnes 生成视频
  publish         把 Markdown 发到公众号草稿箱
  check-prose     用 human-writing 的硬规则检查稿件
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import List

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "vendor"
WP = VENDOR / "wechat-publisher"
HW = VENDOR / "human-writing"
AGNES = VENDOR / "agnes"
WP_CONFIG = WP / "wechat-publisher.yaml"
AGNES_CONFIG = AGNES / "config.json"


def _utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _child_env() -> dict:
    env = os.environ.copy()
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    return env


def _run(cmd: List[str], cwd: Path | None = None) -> int:
    print("$ " + " ".join(str(part) for part in cmd), file=sys.stderr)
    return subprocess.run(
        cmd, cwd=str(cwd) if cwd else None, env=_child_env()
    ).returncode


def _capture(cmd: List[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_child_env(),
    )


def _abs(value: str) -> str:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    return str(path)


def cmd_selfcheck(args: argparse.Namespace) -> int:
    failures: List[str] = []
    print("检查目录")
    for name, path in (
        ("wechat-publisher", WP / "scripts" / "publish.py"),
        ("human-writing", HW / "scripts" / "check_prose.py"),
        ("agnes", AGNES / "scripts" / "agnes.py"),
    ):
        ok = path.is_file()
        print(f"  {name:16} {'OK' if ok else '缺失'}")
        if not ok:
            failures.append(f"{name} 文件缺失: {path}")

    print("\n检查微信配置")
    if not WP_CONFIG.is_file():
        print("  wechat-publisher.yaml 缺失，请先运行安装脚本")
        failures.append("缺少 wechat-publisher.yaml")
    else:
        result = _capture([sys.executable, "scripts/wechat_api.py", "list-accounts"], cwd=WP)
        print(result.stdout.strip() or result.stderr.strip())
        if result.returncode != 0:
            failures.append("微信账号配置读取失败")

        token_check = _capture(
            [
                sys.executable,
                "-c",
                "import sys; sys.path.insert(0,'scripts'); "
                "from wechat_token import get_access_token; "
                "t=get_access_token(); print('access_token OK, length', len(t))",
            ],
            cwd=WP,
        )
        line = (token_check.stdout or token_check.stderr).strip().splitlines()
        print("  " + (line[-1] if line else "token 检查无输出"))
        if token_check.returncode != 0:
            failures.append("微信 access_token 获取失败，检查 AppSecret 和 IP 白名单")

    print("\n检查 Agnes 配置")
    if not AGNES_CONFIG.is_file():
        print("  config.json 缺失，请先运行安装脚本")
        failures.append("缺少 Agnes config.json")
    else:
        result = _capture([sys.executable, "scripts/agnes.py", "check"], cwd=AGNES)
        lines = [
            line for line in (result.stdout or result.stderr).splitlines()
            if line.strip() != "自检通过"
        ]
        print("\n".join(lines).strip())
        if result.returncode != 0:
            failures.append("Agnes 鉴权或模型检查失败")

    print("\n检查 human-writing")
    result = _capture([sys.executable, str(HW / "scripts" / "check_prose.py"), "--help"])
    print("  check_prose.py " + ("OK" if result.returncode == 0 else "不可用"))
    if result.returncode != 0:
        failures.append("human-writing check_prose.py 不可用")

    print("\n" + ("自检通过" if not failures else "自检未通过"))
    for item in failures:
        print("  - " + item)
    return 0 if not failures else 1


def cmd_write_context(args: argparse.Namespace) -> int:
    brief = Path(args.brief).expanduser()
    if not brief.is_file():
        print(f"brief 不存在: {brief}", file=sys.stderr)
        return 1
    result = _capture(
        [
            sys.executable,
            "scripts/writing_context.py",
            _abs(str(brief)),
            "--account",
            args.account,
        ],
        cwd=WP,
    )
    if result.returncode != 0:
        print(result.stderr or result.stdout, file=sys.stderr)
        return result.returncode
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        print("writing_context.py 没有返回合法 JSON", file=sys.stderr)
        print(result.stdout[:1000], file=sys.stderr)
        return 1

    lite = HW / "dist" / "human-writing-lite.md"
    data["prose_layer"] = {
        "skill": "human-writing",
        "instruction": (
            "初稿按 human-writing 的写法。账号 voice 和本人样本优先于通用文风；"
            "human-writing 的硬禁令优先于 wechat-publisher 的风格建议；"
            "图位仍按 images/ 顺序编号写，图注写画面和出处；"
            "排版标记、摘要格式和发布硬门按 wechat-publisher。"
        ),
        "lite": lite.read_text(encoding="utf-8") if lite.is_file() else "",
        "references": {
            "forum_prose": str(HW / "references" / "forum-prose.md"),
            "reality": str(HW / "references" / "reality.md"),
            "revision": str(HW / "references" / "revision.md"),
        },
    }
    text = json.dumps(data, ensure_ascii=False, indent=2)
    if args.out:
        out = Path(args.out).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(str(out.resolve()))
    else:
        print(text)
    return 0


REMOTE_OK = {"--ref", "--ref-image", "--ref-audio", "--first-frame", "--last-frame"}


def _is_remote(value: str) -> bool:
    return value.startswith(("http://", "https://", "data:"))


def _resolve_media_args(kind: str, argv: List[str]) -> List[str]:
    path_flags = {"--out", "-o", "--ref", "--prompt-file", "--config", "--api-key-file"}
    if kind == "video":
        path_flags |= {"--ref-image", "--ref-audio", "--first-frame", "--last-frame"}
    out: List[str] = []
    i = 0
    while i < len(argv):
        token = argv[i]
        if token in path_flags and i + 1 < len(argv):
            value = argv[i + 1]
            if token in REMOTE_OK and _is_remote(value):
                out.extend([token, value])
            else:
                out.extend([token, _abs(value)])
            i += 2
            continue
        matched = next((flag for flag in path_flags if token.startswith(flag + "=")), None)
        if matched:
            value = token.split("=", 1)[1]
            if matched in REMOTE_OK and _is_remote(value):
                out.append(token)
            else:
                out.append(matched + "=" + _abs(value))
            i += 1
            continue
        out.append(token)
        i += 1
    return out


def cmd_media(kind: str, rest: List[str]) -> int:
    return _run(
        [sys.executable, str(AGNES / "scripts" / "agnes.py"), kind, *_resolve_media_args(kind, rest)],
        cwd=AGNES,
    )


def _resolve_publish_args(argv: List[str]) -> List[str]:
    path_flags = {"--input", "-i", "--cover", "-c", "--brief", "--html", "--style", "--temp-dir"}
    out: List[str] = []
    i = 0
    while i < len(argv):
        token = argv[i]
        if token in path_flags and i + 1 < len(argv):
            out.extend([token, _abs(argv[i + 1])])
            i += 2
            continue
        matched = next((flag for flag in path_flags if token.startswith(flag + "=")), None)
        if matched:
            out.append(matched + "=" + _abs(token.split("=", 1)[1]))
            i += 1
            continue
        out.append(token)
        i += 1
    return out


def cmd_publish(rest: List[str], print_command: bool) -> int:
    cmd = [sys.executable, str(WP / "scripts" / "publish.py"), *_resolve_publish_args(rest)]
    if print_command:
        print(" ".join(cmd))
        return 0
    return _run(cmd, cwd=WP)


def cmd_check_prose(rest: List[str]) -> int:
    args = list(rest)
    if args and not args[0].startswith("-"):
        args[0] = _abs(args[0])
    return _run([sys.executable, str(HW / "scripts" / "check_prose.py"), *args], cwd=HW)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="公众号写作发布（人味版），统一调用 wechat-publisher / human-writing / agnes"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("selfcheck", help="检查配置、微信 token 和 Agnes 模型").set_defaults(
        func=cmd_selfcheck
    )

    ctx = sub.add_parser("write-context", help="组装写作 JSON（含 human-writing 文风层）")
    ctx.add_argument("--brief", required=True)
    ctx.add_argument("--account", default="main")
    ctx.add_argument("--out")
    ctx.set_defaults(func=cmd_write_context)

    for kind in ("image", "video"):
        sub.add_parser(kind, help=f"调用 Agnes {kind}（参数原样转发）")

    sub.add_parser("publish", help="发到公众号草稿箱（参数原样转发，支持 --print-command）")
    sub.add_parser("check-prose", help="用 human-writing 检查稿件（参数原样转发）")

    return parser


def main(argv: List[str]) -> int:
    _utf8_stdio()
    passthrough = {"image", "video", "publish", "check-prose"}
    if argv and argv[0] in passthrough:
        command, rest = argv[0], argv[1:]
        if command in ("image", "video"):
            return cmd_media(command, rest)
        if command == "publish":
            print_command = "--print-command" in rest
            return cmd_publish([part for part in rest if part != "--print-command"], print_command)
        return cmd_check_prose(rest)

    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
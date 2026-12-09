#!/usr/bin/env python3
"""
统一生图入口。

默认走项目内置 baoyu_image_gen.ts。需要回退到 Gemini Web 登录版时,
可在 wechat-publisher.yaml 配置:

    image_generation:
      generator: baoyu-danger-gemini-web

"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

from config import ConfigError, get_config, get_global_image_generator, load_env
import forbidden_terms


DEFAULT_GENERATOR = "baoyu-image-gen"
GENERATORS = {"baoyu-image-gen", "baoyu-danger-gemini-web", "agnes-image"}
DEFAULT_AGNES_CLI = Path(__file__).resolve().parent.parent.parent / "agnes" / "scripts" / "agnes.py"


def _script_dir() -> Path:
    return Path(__file__).resolve().parent


def _resolve_generator(account: Optional[str], cli_value: Optional[str]) -> str:
    if cli_value:
        generator = cli_value
    else:
        generator = ""
        try:
            generator = get_config(account).get("image_generator", "") or ""
        except ConfigError:
            generator = ""
        if not generator:
            generator = get_global_image_generator()

    generator = generator.strip() or DEFAULT_GENERATOR
    if generator not in GENERATORS:
        raise SystemExit(
            f"未知 image generator: {generator}. 可选: {', '.join(sorted(GENERATORS))}"
        )
    return generator


def _base_args(args: argparse.Namespace) -> List[str]:
    cmd: List[str] = []
    if args.prompt:
        cmd += ["--prompt", args.prompt]
    if args.promptfiles:
        cmd += ["--promptfiles", *args.promptfiles]
    if args.image:
        cmd += ["--image", args.image]
    if args.model:
        cmd += ["--model", args.model]
    if args.ref:
        cmd += ["--ref", *args.ref]
    if args.json:
        cmd.append("--json")
    return cmd


def _baoyu_image_gen_args(args: argparse.Namespace) -> List[str]:
    cmd = _base_args(args)
    if args.provider:
        cmd += ["--provider", args.provider]
    if args.ar:
        cmd += ["--ar", args.ar]
    if args.size:
        cmd += ["--size", args.size]
    if args.quality:
        cmd += ["--quality", args.quality]
    if args.n:
        cmd += ["--n", str(args.n)]
    return cmd


def _agnes_image_args(args: argparse.Namespace) -> List[str]:
    if args.provider:
        raise SystemExit("agnes-image 不支持 --provider")
    if args.n and args.n > 1:
        raise SystemExit("agnes-image 一次只生成 1 张，不支持 --n > 1")

    cmd: List[str] = []
    if args.prompt:
        cmd += ["--prompt", args.prompt]
    for name in args.promptfiles or []:
        cmd += ["--prompt-file", name]
    cmd += ["--out", args.image]
    if args.model:
        cmd += ["--model", args.model]
    if args.ref:
        cmd += ["--ref", *args.ref]
    if args.size:
        cmd += ["--size", args.size]
    elif args.quality == "2k":
        cmd += ["--size", "2K"]
    if args.ar:
        cmd += ["--ratio", args.ar]
    if args.json:
        cmd.append("--json")
    return cmd


def _agnes_image_command(args: argparse.Namespace) -> List[str]:
    cli = Path(os.environ.get("AGNES_IMAGE_CLI", DEFAULT_AGNES_CLI)).expanduser()
    if not cli.is_file():
        raise SystemExit(
            f"找不到 agnes-image CLI: {cli}\n"
            "请安装 agnes-image skill，或设置 AGNES_IMAGE_CLI 指向 agnes_image.py。"
        )
    return [sys.executable, str(cli), "image", *_agnes_image_args(args)]


def _danger_gemini_web_args(args: argparse.Namespace) -> List[str]:
    unsupported = []
    for name in ("provider", "ar", "size", "quality", "n"):
        if getattr(args, name):
            unsupported.append(f"--{name}")
    if unsupported:
        raise SystemExit(
            "baoyu-danger-gemini-web 不支持这些 baoyu-image-gen 专属参数: "
            + ", ".join(unsupported)
        )
    return _base_args(args)


def build_command(args: argparse.Namespace) -> tuple[str, List[str]]:
    load_env()
    generator = _resolve_generator(args.account, args.generator)
    scripts = _script_dir()

    if generator == "agnes-image":
        return generator, _agnes_image_command(args)

    if generator == "baoyu-danger-gemini-web":
        return generator, [
            "bun",
            str(scripts / "baoyu_danger_gemini_web" / "main.ts"),
            *_danger_gemini_web_args(args),
        ]

    return generator, [
        "bun",
        str(scripts / "baoyu_image_gen.ts"),
        *_baoyu_image_gen_args(args),
    ]


def parse_args(argv: List[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="统一生图入口")
    parser.add_argument("--account", help="用于读取 wechat-publisher.yaml 中的 image_generator")
    parser.add_argument(
        "--generator",
        choices=sorted(GENERATORS),
        help="覆盖配置中的生图后端",
    )
    parser.add_argument("-p", "--prompt")
    parser.add_argument("--promptfiles", nargs="+")
    parser.add_argument("--image", required=True)
    parser.add_argument("-m", "--model")
    parser.add_argument("--ref", nargs="+")
    parser.add_argument("--provider")
    parser.add_argument("--ar")
    parser.add_argument("--size")
    parser.add_argument("--quality")
    parser.add_argument("--n", type=int)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--print-command", action="store_true")
    return parser.parse_args(argv)


def _prompt_sources(args: argparse.Namespace) -> dict:
    """要发给生图后端的文字:--prompt 和每个 --promptfiles 文件(不存在的交给后端报错)。"""
    sources = {"prompt": args.prompt or ""}
    for name in args.promptfiles or []:
        path = Path(name)
        if path.is_file():
            sources[f"promptfile {path.name}"] = path.read_text(encoding="utf-8")
    return sources


def main(argv: List[str]) -> int:
    args = parse_args(argv)
    # 图里的字生成后查不了,禁用词在 prompt 阶段就拦下
    forbidden_terms.abort_if_found(_prompt_sources(args))
    generator, cmd = build_command(args)

    if args.print_command:
        print("generator:", generator)
        print(" ".join(cmd))
        return 0

    env = os.environ.copy()
    env["WECHAT_PUBLISHER_IMAGE_GENERATOR_USED"] = generator
    return subprocess.run(cmd, env=env, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

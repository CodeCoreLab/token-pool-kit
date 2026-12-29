#!/usr/bin/env python3
"""Validate a skill package and import it into Magpie's library."""
import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
SKIP_DIRS = {".git", "__pycache__", "node_modules"}


def frontmatter_name(skill_file):
    lines = skill_file.read_text(encoding="utf-8-sig").splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("SKILL.md 缺少 YAML frontmatter")
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if re.match(r"^name\s*:", line):
            name = line.split(":", 1)[1].strip().strip('"\'')
            if not NAME_RE.fullmatch(name):
                raise ValueError(f"skill name 非法: {name}")
            return name
    raise ValueError("frontmatter 缺少合法 name")


def validate_directory(source):
    """Only a single, named skill directory is accepted."""
    source = source.resolve()
    if not source.is_dir():
        raise ValueError(f"目录不存在: {source}")
    direct = source / "SKILL.md"
    if direct.is_file():
        name = frontmatter_name(direct)
        if source.name != name:
            raise ValueError(f"目录名 {source.name} 必须与 skill name {name} 一致")
        return name, source
    candidates = []
    for root, dirs, files in os.walk(source):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        if "SKILL.md" in files:
            skill_file = Path(root) / "SKILL.md"
            name = frontmatter_name(skill_file)
            if skill_file.parent.name != name:
                raise ValueError(f"目录名 {skill_file.parent.name} 必须与 skill name {name} 一致")
            candidates.append((name, skill_file.parent))
    if len(candidates) != 1:
        raise ValueError(f"压缩包必须恰好包含 1 个 skill 目录，实际 {len(candidates)} 个")
    return candidates[0]


def validate_package(source):
    source = Path(source).expanduser().resolve()
    if source.is_dir():
        return validate_directory(source), None
    if not source.is_file() or source.suffix.lower() != ".zip":
        raise ValueError("输入必须是 skill 目录或 .zip 包")
    temp = Path(tempfile.mkdtemp(prefix="magpie-skill-import-"))
    with zipfile.ZipFile(source) as archive:
        for member in archive.infolist():
            path = Path(member.filename)
            if path.is_absolute() or ".." in path.parts:
                raise ValueError(f"zip 包含非法路径: {member.filename}")
            if member.file_size > 32 * 1024 * 1024:
                raise ValueError(f"单个文件超过 32 MiB: {member.filename}")
        archive.extractall(temp)
    return validate_directory(temp), temp


def import_skill(source, library, dry_run=False, replace=False):
    (name, skill_dir), temp = validate_package(source)
    library = library.expanduser().resolve()
    target = library / name
    backup = None
    try:
        if target.exists() or target.is_symlink():
            if target.is_symlink():
                raise ValueError("目标是符号链接；为保护原目录，不自动替换")
            if not replace:
                raise ValueError(f"skill 已存在: {target}；需替换时显式加 --replace")
            if dry_run:
                backup = str(library / f".{name}.backup")
            else:
                backup = library / f".{name}.backup"
                if backup.exists():
                    shutil.rmtree(backup)
                target.rename(backup)
        if not dry_run:
            library.mkdir(parents=True, exist_ok=True)
            shutil.copytree(skill_dir, target)
            if frontmatter_name(target / "SKILL.md") != name:
                raise RuntimeError("导入后复核失败")
        return {"ok": True, "dry_run": dry_run, "name": name,
                "target": str(target), "backup": str(backup) if backup else None}
    except Exception:
        if not dry_run and backup is not None and backup.exists():
            if target.exists():
                shutil.rmtree(target)
            backup.rename(target)
        raise
    finally:
        if temp is not None:
            shutil.rmtree(temp, ignore_errors=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="skill 目录或 zip 包")
    parser.add_argument("--library", type=Path,
                        default=Path(os.environ.get("MAGPIE_HOME", "~/.config/magpie")) / "library" / "skills")
    parser.add_argument("--dry-run", action="store_true", help="只校验，不写盘")
    parser.add_argument("--replace", action="store_true", help="替换同名目录；替换失败自动回滚")
    parser.add_argument("--sync", action="store_true", help="导入后执行 magpie library sync")
    args = parser.parse_args(argv)
    try:
        result = import_skill(args.source, args.library, args.dry_run, args.replace)
        if args.sync and not args.dry_run:
            import subprocess
            sync = subprocess.run(["magpie", "library", "sync"], capture_output=True, text=True)
            result["sync"] = {"ok": sync.returncode == 0,
                              "message": (sync.stdout + sync.stderr)[-2000:]}
            if sync.returncode != 0:
                raise RuntimeError("magpie library sync 失败")
        if args.sync or not args.dry_run:
            backup = Path(result["backup"]) if result["backup"] else None
            if backup is not None and backup.exists():
                backup.rename(backup.with_name(backup.name + ".keep"))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, zipfile.BadZipFile, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

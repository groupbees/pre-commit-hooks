"""Fail when a Dockerfile image tag disagrees with the version mise.toml pins.

A tool pinned in mise.toml (python, uv, java, node, go, rust, terraform) and
the image a Dockerfile builds from must be the same version, or the developer
and the container run two different ones. Each Dockerfile tracked by git is
compared with the nearest mise.toml above it. Versions are compared on the
components both sides give: `python:3.13-slim` agrees with python 3.13.11,
`python:3.12-slim` does not.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

# Image repository (registry and `library/` stripped) -> mise tool.
IMAGE_TOOLS: dict[str, str] = {
    "python": "python",
    "eclipse-temurin": "java",
    "amazoncorretto": "java",
    "ghcr.io/graalvm/native-image-community": "java",
    "ghcr.io/graalvm/jdk-community": "java",
    "node": "node",
    "golang": "go",
    "rust": "rust",
    "hashicorp/terraform": "terraform",
    "ghcr.io/astral-sh/uv": "uv",
}

MISE_FILES = ("mise.toml", ".mise.toml")
DOCKERFILE = re.compile(r"(^|/)(Dockerfile[^/]*|[^/]+\.Dockerfile)$")
LEADING_VERSION = re.compile(r"^v?(\d+(?:[._+]\d+)*)")
# Version hints carried after the leading version of a tag:
# `uv:0.14.0-python3.13-bookworm-slim`, `maven:3.9-eclipse-temurin-25`.
EMBEDDED = {
    "python": re.compile(r"(?:^|-)python(\d+(?:\.\d+)*)"),
    "java": re.compile(r"(?:^|-)(?:eclipse-temurin|temurin|jdk)-?(\d+(?:\.\d+)*)"),
}


@dataclass(frozen=True)
class Mismatch:
    dockerfile: Path
    line: int
    image: str
    tool: str
    image_version: str
    mise_version: str
    mise_file: Path

    def __str__(self) -> str:
        return (
            f"{self.dockerfile}:{self.line}: {self.image} has {self.tool} "
            f"{self.image_version}, {self.mise_file} pins {self.mise_version}"
        )


def components(version: str) -> tuple[int, ...]:
    """`temurin-25.0.5+8.0.LTS` -> (25, 0, 5, 8, 0); `3.13` -> (3, 13)."""
    numbers = re.sub(r"^[a-z][a-z-]*-(?=\d)", "", version.strip().lower())
    match = LEADING_VERSION.match(numbers)
    if not match:
        return ()
    return tuple(int(part) for part in re.split(r"[._+]", match.group(1)))


def agree(image_version: str, mise_version: str) -> bool:
    image, mise = components(image_version), components(mise_version)
    if not image or not mise:
        return True  # `latest`, a codename: nothing to compare
    shared = min(len(image), len(mise))
    return image[:shared] == mise[:shared]


def tool_name(key: str) -> str:
    """`aqua:astral-sh/uv` -> `uv`; `python` -> `python`."""
    return key.split(":")[-1].split("/")[-1]


def mise_tools(path: Path) -> dict[str, str]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    tools: dict[str, str] = {}
    for key, value in data.get("tools", {}).items():
        if isinstance(value, list):
            value = value[0] if value else ""
        if isinstance(value, dict):
            value = value.get("version", "")
        if isinstance(value, str) and value:
            tools[tool_name(key)] = value
    return tools


def nearest_mise(dockerfile: Path, root: Path) -> Path | None:
    for directory in (dockerfile.parent, *dockerfile.parent.parents):
        for name in MISE_FILES:
            candidate = directory / name
            if candidate.is_file():
                return candidate
        if directory == root:
            break
    return None


def substitute(text: str, args: dict[str, str]) -> str:
    def value(match: re.Match[str]) -> str:
        name = match.group(1) or match.group(3)
        default = match.group(2)
        return args.get(name, default if default is not None else match.group(0))

    return re.sub(r"\$\{(\w+)(?::-([^}]*))?\}|\$(\w+)", value, text)


def logical_lines(text: str) -> list[tuple[int, str]]:
    """Joins backslash continuations, drops comments; keeps the first line number."""
    lines: list[tuple[int, str]] = []
    buffer, start = "", 0
    for number, raw in enumerate(text.splitlines(), start=1):
        stripped = raw.strip()
        if not buffer and (not stripped or stripped.startswith("#")):
            continue
        if not buffer:
            start = number
        if stripped.endswith("\\"):
            buffer += stripped[:-1] + " "
            continue
        lines.append((start, buffer + stripped))
        buffer = ""
    if buffer:
        lines.append((start, buffer))
    return lines


def image_refs(text: str) -> list[tuple[int, str]]:
    """Every image a Dockerfile pulls: FROM and COPY/RUN --from=<image>."""
    args: dict[str, str] = {}
    stages: set[str] = set()
    refs: list[tuple[int, str]] = []
    for number, line in logical_lines(text):
        instruction, _, rest = line.partition(" ")
        instruction = instruction.upper()
        if instruction == "ARG":
            name, sep, default = rest.strip().partition("=")
            if sep and name not in args:
                args[name.strip()] = default.strip().strip("\"'")
        elif instruction == "FROM":
            words = [w for w in rest.split() if not w.startswith("--")]
            if words:
                refs.append((number, substitute(words[0], args)))
            if len(words) >= 3 and words[1].upper() == "AS":
                stages.add(words[2].lower())
        elif instruction in {"COPY", "RUN"}:
            for match in re.finditer(r"--from=(\S+)", rest):
                refs.append((number, substitute(match.group(1), args)))
    return [(n, ref) for n, ref in refs if ref.lower() not in stages and "$" not in ref]


def split_image(ref: str) -> tuple[str, str]:
    """`docker.io/library/python:3.13-slim@sha256:...` -> (`python`, `3.13-slim`)."""
    ref = ref.split("@", 1)[0]
    name, tag = ref, ""
    if ":" in ref.rsplit("/", 1)[-1]:
        name, tag = ref.rsplit(":", 1)
    name = re.sub(r"^(docker\.io/|index\.docker\.io/)", "", name)
    name = re.sub(r"^library/", "", name)
    return name.lower(), tag


def image_versions(name: str, tag: str) -> dict[str, str]:
    """The tool versions an image tag states."""
    versions: dict[str, str] = {}
    if not tag:
        return versions
    tool = IMAGE_TOOLS.get(name)
    leading = LEADING_VERSION.match(tag)
    if tool and leading:
        versions[tool] = leading.group(1)
    rest = tag[leading.end() :] if leading else tag
    for embedded_tool, pattern in EMBEDDED.items():
        match = pattern.search(rest)
        if match and embedded_tool not in versions:
            versions[embedded_tool] = match.group(1)
    return versions


def check(dockerfile: Path, root: Path) -> list[Mismatch]:
    mise_file = nearest_mise(dockerfile, root)
    if mise_file is None:
        return []
    pinned = mise_tools(mise_file)
    mismatches = []
    for line, ref in image_refs(dockerfile.read_text(encoding="utf-8")):
        name, tag = split_image(ref)
        for tool, version in image_versions(name, tag).items():
            if tool in pinned and not agree(version, pinned[tool]):
                mismatches.append(
                    Mismatch(
                        dockerfile.relative_to(root),
                        line,
                        ref,
                        tool,
                        version,
                        pinned[tool],
                        mise_file.relative_to(root),
                    )
                )
    return mismatches


def tracked_dockerfiles(root: Path) -> list[Path]:
    listed = subprocess.run(
        ["git", "ls-files", "-z"], cwd=root, check=True, capture_output=True, text=True
    ).stdout
    return [root / path for path in listed.split("\0") if path and DOCKERFILE.search(path)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="*", help="ignored: every tracked Dockerfile is checked")
    parser.parse_args(argv)
    root = Path.cwd()
    mismatches = [m for dockerfile in tracked_dockerfiles(root) for m in check(dockerfile, root)]
    for mismatch in mismatches:
        print(mismatch)
    if mismatches:
        print(
            "Bump the image tag and mise.toml to the same version, in the same change.",
            file=sys.stderr,
        )
    return 1 if mismatches else 0


if __name__ == "__main__":
    raise SystemExit(main())

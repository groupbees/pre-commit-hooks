#!/usr/bin/env bash
# Runs every hook of .pre-commit-hooks.yaml against a copy of tests/fixture,
# through `pre-commit try-repo`, and checks that each one passes or fails as
# expected. Needs pre-commit and uv on PATH (`mise run test`).
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
cases="$repo/tests/cases"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
failures=0

# A throwaway git repo holding the fixture: hooks only see tracked files.
cp -R "$repo/tests/fixture/." "$work/"
cd "$work"
git init -q
git add -A

# expect <pass|fail> <description> <hook id> [pre-commit run args...]
expect() {
  local want=$1 what=$2 hook=$3
  shift 3
  local got=pass
  pre-commit try-repo "$repo" "$hook" "$@" >"$work/.out" 2>&1 || got=fail
  if [[ $got == "$want" ]]; then
    printf 'ok    %-5s %s\n' "$want" "$what"
  else
    printf 'FAIL  wanted %s, got %s: %s\n' "$want" "$got" "$what"
    sed 's/^/      /' "$work/.out"
    failures=$((failures + 1))
  fi
}

# Copies a case file into the fixture and stages it.
stage() {
  cp "$cases/$1" "src/fixture/$2"
  git add "src/fixture/$2"
}

expect pass "uv-ruff-check accepts a clean module" uv-ruff-check --files src/fixture/ok.py
expect pass "uv-ruff-format accepts a formatted module" uv-ruff-format --files src/fixture/ok.py
expect pass "uv-mypy accepts a typed package" uv-mypy --all-files

stage ruff-check-fail.py unused_import.py
expect fail "uv-ruff-check fixes an unused import" uv-ruff-check --files src/fixture/unused_import.py
expect pass "uv-ruff-check passes once fixed" uv-ruff-check --files src/fixture/unused_import.py

stage ruff-format-fail.py unformatted.py
expect fail "uv-ruff-format reformats a module" uv-ruff-format --files src/fixture/unformatted.py
expect pass "uv-ruff-format passes once formatted" uv-ruff-format --files src/fixture/unformatted.py

stage mypy-fail.py untyped.py
expect fail "uv-mypy rejects an untyped function under strict" uv-mypy --all-files

for message in "$cases"/msg-*.txt; do
  name=$(basename "$message" .txt)
  want=${name#msg-}
  want=${want%%-*}
  expect "$want" "no-ai-attribution: ${name#msg-"$want"-}" no-ai-attribution \
    --hook-stage commit-msg --commit-msg-filename "$message"
done

# mise-docker-sync: each case of tests/docker-sync goes into svc/ of a fresh
# repository whose root mise.toml pins python 3.13.11, so pass-nested-mise
# also proves that the nearest mise.toml wins.
for case in "$repo"/tests/docker-sync/*/; do
  name=$(basename "$case")
  want=${name%%-*}
  sync="$work/sync-$name"
  mkdir -p "$sync/svc"
  cp "$case"* "$sync/svc/"
  printf '[tools]\npython = "3.13.11"\n' >"$sync/mise.toml"
  git -C "$sync" init -q
  git -C "$sync" add -A
  cd "$sync"
  expect "$want" "mise-docker-sync: ${name#"$want"-}" mise-docker-sync --all-files
  cd "$work"
done

# The repository's own commit-msg hook (.pre-commit-config.yaml) must keep the
# published pattern.
published=$(grep -A6 'id: no-ai-attribution' "$repo/.pre-commit-hooks.yaml" | grep 'entry:' | sed 's/^ *//')
own=$(grep -A6 'id: no-ai-attribution' "$repo/.pre-commit-config.yaml" | grep 'entry:' | sed 's/^ *//')
if [[ $published == "$own" ]]; then
  echo "ok    same  no-ai-attribution pattern in .pre-commit-config.yaml"
else
  echo "FAIL  .pre-commit-config.yaml no-ai-attribution entry differs from .pre-commit-hooks.yaml"
  failures=$((failures + 1))
fi

if ((failures > 0)); then
  echo "$failures check(s) failed"
  exit 1
fi
echo "all checks passed"

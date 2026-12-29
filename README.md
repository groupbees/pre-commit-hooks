# GroupBees pre-commit hooks

[![CI](https://github.com/groupbees/pre-commit-hooks/actions/workflows/ci.yml/badge.svg)](https://github.com/groupbees/pre-commit-hooks/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

[pre-commit](https://pre-commit.com) hooks shared by the GroupBees projects.
This repository holds **how** a tool is run (entry, arguments, file types);
the **version** of the tool stays in each project's lockfile, so the hook, the
editor and CI run the same ruff and mypy.

| Hook | Runs | Stage |
|---|---|---|
| `uv-ruff-check` | `uv run --frozen ruff check --fix --force-exclude` | pre-commit |
| `uv-ruff-format` | `uv run --frozen ruff format --force-exclude` | pre-commit |
| `uv-mypy` | `uv run --frozen mypy` on the paths of `[tool.mypy] files` | pre-commit |
| `mise-docker-sync` | Fails when a Dockerfile image tag (`FROM`, `COPY --from`) states a version of python, uv, java, node, go, rust or terraform that the nearest `mise.toml` pins differently | pre-commit |
| `no-ai-attribution` | Rejects a `Co-authored-by:` naming an AI tool and a `Generated with Claude/Copilot/…` line; human co-authors pass | commit-msg |

## Usage

In a Python project managed with uv, with ruff and mypy as dev dependencies
(`uv add --dev ruff mypy`) and their configuration in `pyproject.toml`:

```yaml
# .pre-commit-config.yaml
default_install_hook_types:
  - pre-commit
  - commit-msg

repos:
  - repo: https://github.com/groupbees/pre-commit-hooks
    rev: <commit sha>  # frozen: v0.1.0
    hooks:
      - id: uv-ruff-check
      - id: uv-ruff-format
      - id: uv-mypy
      - id: mise-docker-sync
      - id: no-ai-attribution
```

```bash
pre-commit autoupdate --freeze --repo https://github.com/groupbees/pre-commit-hooks
pre-commit install
```

- **Pin by SHA** with the `# frozen:` comment; Dependabot's `pre-commit`
  ecosystem keeps both up to date.
- `default_install_hook_types` is what makes `pre-commit install` install the
  `commit-msg` hook.
- The `uv-*` hooks are `language: system`: `uv` must be on `PATH`, in CI too.
- `mise-docker-sync` compares the components both sides give:
  `python:3.13-slim` agrees with `python = "3.13.11"`, `python:3.12-slim` does
  not. It reads `ARG` defaults used in tags (`eclipse-temurin:${JAVA_VERSION}-jre`),
  the uv image's embedded Python (`uv:0.14.0-python3.13-…`) and the JDK of a
  Maven image (`maven:3.9-eclipse-temurin-25`). Dependabot bumps the image tag
  but not `mise.toml`: this hook makes that PR fail until both match.
- mypy reads `[tool.mypy] files` (for example `files = ["src", "tests"]`): it
  checks the whole program, never single files.

The full conventions (baseline hooks, yamllint, other stacks) are in the
`pre-commit-conventions` skill of
[skills-core](https://github.com/tosun-si/skills-core).

## Development

Requires [mise](https://mise.jdx.dev).

```bash
mise trust && mise install
pre-commit install
mise run test   # every hook against tests/fixture, through pre-commit try-repo
mise run lint   # this repository's own hooks
```

Add a hook: declare it in `.pre-commit-hooks.yaml`, add pass and fail cases
to `tests/run.sh`, and document it in the table above.

## Releases

A `vX.Y.Z` annotated tag on `main` creates the GitHub Release (tag message as
intro, merged PRs below). The release notes are the changelog.

## License

[Apache-2.0](LICENSE)

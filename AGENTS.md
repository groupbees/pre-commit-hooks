# AGENTS.md

pre-commit hooks shared by the GroupBees projects (`.pre-commit-hooks.yaml`),
consumed by SHA from each project's `.pre-commit-config.yaml`.

- A hook holds how a tool runs, never its version: the `uv-*` hooks call
  `uv run --frozen`, so ruff and mypy come from the calling project's
  `uv.lock`. Do not add `additional_dependencies` or a pinned tool here.
- Hooks written in Python live at the root (`mise_docker_sync.py`), standard
  library only, packaged by `pyproject.toml` (`language: python`): pre-commit
  installs this repository into the hook's virtualenv. Bump its `version`
  with each release.
- Every hook has pass and fail cases in `tests/run.sh` (`mise run test`), or in
  `tests/docker-sync/<pass|fail>-<case>/` for `mise-docker-sync`; the CI
  `Test hooks` job runs them. A new hook without cases is not done.
- No Docker hooks, no hook that runs a test suite or needs the network.
- Changing an `entry` or `args` changes every consumer at their next bump:
  call it out in the PR and in the release tag message.
- The `no-ai-attribution` pattern exists twice (the published hook and this
  repo's own `.pre-commit-config.yaml`); `tests/run.sh` fails if they differ.
- Conventions: `pre-commit-conventions` skill. Commits and PRs follow
  `commit-groupbees` / `pr-groupbees`; tags follow `tag-opensource`.
- Keep `README.md` (hook table, usage) and this file in sync with the hooks.

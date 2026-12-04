# Contributing to streamclipper

Thanks for helping! Bug reports, docs fixes and pull requests are all welcome.

## Set up

```bash
git clone https://github.com/nishankk18/streamclipper.git
cd streamclipper
python -m venv .venv && . .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

You need FFmpeg on `PATH` for the demo workspace. The test suite needs no GPU, Docker or network.

## Before you open a pull request

```bash
ruff check .        # lint
pytest              # unit tests
```

- Keep pull requests focused: one fix or feature each.
- Add or update tests for behaviour changes. Don't weaken existing tests to make them pass.
- Never commit footage, posting queues, `streamclipper.toml`, `.env` files, cookies or API keys.
  Use the fictional names from `examples/` in tests and docs.
- Update `README.md` when you add a flag or command.

## Changing the OpenShorts patch

`openshorts-patch/` is applied to a pinned OpenShorts commit (see the README quick start).

1. Apply the patch to a fresh checkout of that commit and copy `openshorts-patch/files/` in.
2. Make your change in the OpenShorts checkout.
3. Regenerate the diff for tracked files with `git -C openshorts diff > openshorts-patch/openshorts.diff`,
   and copy new files back into `openshorts-patch/files/`.
4. Run the patch tests there: `pytest tests/test_gameplay_layout.py tests/test_content_context.py`.
   CI runs the same check.

## Commit messages

Short imperative subject (`Add Kick VOD support`), with a body explaining *why* when it isn't obvious.

## Reporting security issues

Please don't open public issues for vulnerabilities. See [SECURITY.md](SECURITY.md).

# tezkinobot: rules for people and agents

## Delivery
- `main` changes only through a pull request with green CI. Never push to `main` directly.
- Conventional Commits. No AI attribution in commits or pull requests.
- Before a pull request, in `platform/backend`:
  - `uv run ruff check app tests`
  - `uv run ruff format --check app tests`
  - `uv run mypy --strict`
  - `uv run lint-imports --no-cache`
  - `uv run pytest tests`
- Dependencies: `pyproject.toml` ranges plus `uv.lock`; install with `uv sync --frozen --project platform/backend --all-groups`.
- Never start the live bot, the web service or a deploy from a session or a test. Tests use fakes and an in-memory database.

## Layout
- `platform/backend/app/modules/<feature>/{domain,application,infrastructure,presentation}`: feature code. Features in
  this repository: `storage`, `access_entitlement`, `identity_auth`, `catalog`, `library`, `notifications`. A feature has
  only the layers it needs.
- `domain` imports no framework. `application` imports no infrastructure and no presentation. Features do not import each
  other except the pairs named in `[tool.importlinter]` in `platform/backend/pyproject.toml`, each with its reason.
- `platform/backend/app/presentation/`: bot handlers and the HTTP routes that have not moved into a module yet. Presentation
  does not build SQL: queries live in the infrastructure of the module that owns the table, as named functions with the same
  statement, session and commit points. The AST guard in `tests/test_storage_presentation_contract.py` checks the storage
  presentation now; it covers all of presentation once the open move PRs are merged.
- Commits stay in the code that owns the transaction (the handler or route), not in the query helpers.
- Outside the layers, each with its reason: `app/main.py` (entry point and composition root), `app/config.py` (settings
  from the environment), `app/composition/access.py` (composition root of the access wiring), `app/__init__.py` (package
  marker).

## Moves
- A move changes no behaviour. Characterization tests come first where a path has no test. Then the move, then a proof:
  a function comparison (same statements, same order) and the constant comparison for table names, callback data, routes
  and limits.
- A defect found in old code is reported, not fixed inside a move.

## Texts
- User-facing texts are in `platform/backend/app/presentation/bot/` locale files today. The plan is Fluent (`.ftl`) with
  every key in `uz`, `ru` and `en`; translators edit the files, a script never translates.

## Operations
- Ops endpoints `/health`, `/ready` and `/metrics` are the target shape on 127.0.0.1 with their own port. Check the
  current state in `docs/deploy/` before you rely on them.
- Secrets (bot token, database URL, Sentry DSN, Healthchecks key) come from the environment or `.env`; never print them.

## Safety
- Never commit `.env` or plain secrets. Use sops for secret files; the private key stays with the owner.
- Never log or report tokens, passwords or private messages.
- Public repository: names of commits, branches, pull requests and tests say what is expected now, never how something
  could be abused.

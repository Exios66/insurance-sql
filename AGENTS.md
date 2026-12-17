# Working in this repository

## Commits, pull requests and merges

- Author commits as **Exios66** (`Exios66 <148591095+Exios66@users.noreply.github.com>`).
- Never put session links (for example `claude.ai/code/session_…`), `Claude-Session:` or `Co-Authored-By:` trailers, or "Generated with" tool footers in commit messages or pull request bodies. Write plain messages.
- Work on a short-lived branch and open a pull request. Land it in `main` by **squash merge**, with a squash title ending in the PR number, e.g. `Add reserving core (#2)`, and a body that summarises the change. `main` stays a clean, one-commit-per-PR history.

## Build and verify

```bash
uv sync          # Python, dbt-duckdb and test dependencies
make all         # fetch + hash-check data, dbt build (models + tests), golden tests
```

- `make all` must pass from a clean clone before a pull request is merged. There is no hosted CI: do not add GitHub Actions workflows. Record the command and its result in the pull request instead.
- Numbers in `README.md` and `DESIGN.md` come from `results/results.json`. After changing a model, run `make results`, review and commit the diff, and update the documents to match; `make all` fails if either is stale. Never edit a number by hand.
- Raw data is pinned by SHA-256 in `data/manifest.csv`. A mismatch is a hard failure, not something to update silently.

# Agentic Go Contributor

An agentic AI system that takes a GitHub issue from an approved open-source **Go** project, understands the repository, localises the relevant code, plans and applies a fix, validates it with the project's real toolchain (`go build` / `go test` / `go vet`), and produces a pull-request title and body.

> **Default LLM: Google Gemini** — free tier available at https://aistudio.google.com. Set `GEMINI_API_KEY` and run. Anthropic and OpenAI keys also work (flip one env var).

---

## Quick Start

```bash
# 1. Clone and install
git clone <repo-url> agentic-go-contributor
cd agentic-go-contributor
curl -LsSf https://astral.sh/uv/install.sh | sh   # install uv (fast Python pkg manager)
uv sync

# 2. Set your API key (.env is gitignored)
cp .env.example .env
# edit .env → set GEMINI_API_KEY=...

# 3. Run (dry-run: no edits, just localization + plan)
uv run go-contributor run \
  --issue https://github.com/spf13/cobra/issues/2177 \
  --dry-run

# 4. Full run (edits code, validates, produces diff + PR summary)
uv run go-contributor run \
  --issue https://github.com/spf13/cobra/issues/2177
```

Artifacts appear in `runs/<run-id>/`: `changes.diff`, `pr.md`, `plan.md`, `localization.md`, `trace.jsonl`.

---

## Supported Projects

| Short name | Repository | Branch |
|---|---|---|
| `gin` | `gin-gonic/gin` | `master` |
| `cobra` | `spf13/cobra` | `main` |
| `validator` | `go-playground/validator` | `master` |
| `golangci-lint` | `golangci/golangci-lint` | `master` |

Adding a new project = dropping a new `config/projects/<name>.yaml`. No code changes.

---

## Prerequisites

| Tool | Required | Notes |
|---|---|---|
| Python 3.11+ | Yes | managed by uv |
| Go 1.22+ | Yes | `go` on PATH |
| `ripgrep` (`rg`) | Yes | `brew install ripgrep` / `apt install ripgrep` |
| `goimports` | Recommended | `go install golang.org/x/tools/cmd/goimports@latest` |
| `golangci-lint` | Recommended | https://golangci-lint.run/usage/install/ |
| `git` | Yes | for branch/diff |
| An LLM API key | Yes | Gemini (free), Anthropic, or OpenAI |

---

## Setup

### Option A — Local (uv)

```bash
uv sync                  # installs all Python deps
cp .env.example .env     # fill in GEMINI_API_KEY
```

### Option B — Docker (zero host setup, recommended for reviewers)

```bash
docker compose build
docker compose run --rm agent \
  go-contributor run --issue https://github.com/spf13/cobra/issues/2177
```

The image bundles Go, ripgrep, golangci-lint, goimports, and all Python dependencies.

---

## Environment Variables (`.env`)

```bash
# Required: pick one provider
GEMINI_API_KEY=...           # free tier at https://aistudio.google.com
# ANTHROPIC_API_KEY=...
# OPENAI_API_KEY=...

LLM_PROVIDER=gemini          # gemini | anthropic | openai | local
LLM_MODEL=gemini-2.5-pro     # model ID

# Optional: GitHub (higher rate limits / --open-pr)
# GITHUB_TOKEN=...
```

---

## Usage

```bash
# Dry run: ingest + localize + plan only (no code edits) — safe to try first
uv run go-contributor run --issue <url> --dry-run

# Full run (edits, validates, writes diff + PR summary)
uv run go-contributor run --issue <url>

# Specify repo + issue number instead of full URL
uv run go-contributor run --repo spf13/cobra --issue 2177

# Open a draft PR (needs GITHUB_TOKEN and push access to a fork)
uv run go-contributor run --issue <url> --open-pr

# Use a different provider/model
uv run go-contributor run --issue <url> --provider anthropic --model claude-sonnet-4-6

# Tighten iteration budget
uv run go-contributor run --issue <url> --max-iters 4

# List available project profiles
uv run go-contributor list-projects

# Inspect a previous run
uv run go-contributor show-run <run-id>
```

---

## Architecture

The system is a **7-phase scaffolded pipeline** with an inner agentic tool-use loop for editing:

```
Issue URL
   │
   ▼
1. INGEST       — fetch issue + comments; clone/checkout repo at base commit
   │
   ▼
2. REPO MAP     — tree-sitter symbol index + package graph (cached by commit)
   │
   ▼
3. LOCALIZE     — ripgrep keyword search → LLM ranks files w/ rationale
   │              → localization.md
   ▼
4. PLAN         — structured change plan + scope/risk gate
   │              → plan.md
   ▼
5. EDIT ⇄ VALIDATE  (agentic tool-use loop)
   │   tools: read_file, search_code, edit_file, create_file,
   │           run_build, run_tests, run_vet, run_fmt, get_diff
   │   gofmt/goimports auto-applied after each edit
   │   iterate until green OR max_iters
   │              → changes.diff, validation.log
   ▼
6. SUMMARIZE    — PR title + body (template-aware, Fixes #n)
   │              → pr.md
   ▼
7. DELIVER      — branch + diff + PR summary; optional --open-pr
```

### Key Design Choices

- **Transparent phases** — each phase is a plain Python function; no framework magic.
- **Real Go toolchain** — validation uses the exact `go build`/`test`/`vet`/`golangci-lint` the project's CI uses.
- **Provider-agnostic LLM** — Gemini (default), Anthropic, OpenAI, or a local OpenAI-compatible endpoint. Swap with one env var.
- **Structured outputs** — plan + localization use Pydantic-validated JSON from the LLM (Gemini `response_schema`), not fragile regex extraction.
- **Scope gate** — rejects plans that exceed file/line thresholds or match risky patterns (auth, crypto, release tooling).
- **Config-driven projects** — add a new repo by dropping a YAML file.

---

## Project Structure

```
.
├── config/
│   ├── settings.yaml          # LLM provider, budgets, retrieval flags
│   └── projects/
│       ├── gin.yaml
│       ├── cobra.yaml
│       ├── validator.yaml
│       └── golangci-lint.yaml
├── src/go_contributor/
│   ├── cli.py                 # Typer entrypoint
│   ├── orchestrator.py        # phase state machine
│   ├── config.py              # Pydantic config models + loaders
│   ├── state.py               # AgentState dataclass
│   ├── llm/                   # gemini.py, anthropic.py, openai.py (+ base protocol)
│   ├── tools/                 # fs.py, search.py, repo_map.py, go_tools.py, git_tools.py
│   ├── github/                # issues.py, pr.py
│   ├── retrieval/             # lexical.py (ripgrep + keyword extraction)
│   ├── phases/                # ingest, localize, plan, edit, validate, summarize
│   └── prompts/               # system.md, localize.md, plan.md, edit.md, pr_summary.md
├── runs/                      # per-run artifacts (gitignored)
│   └── <run-id>/
│       ├── trace.jsonl        # every phase, prompt, tool call, result
│       ├── localization.md    # file selection + rationale
│       ├── plan.md            # change plan + scope gate decision
│       ├── changes.diff       # the patch (core deliverable)
│       ├── validation.log     # build/test/vet output
│       └── pr.md              # PR title + body
├── samples/                   # committed example outputs for reviewers
├── tests/                     # pytest unit tests
├── pyproject.toml
├── Dockerfile
└── docker-compose.yml
```

---

## Configuration

### `config/settings.yaml`

```yaml
llm:
  provider: gemini          # gemini | anthropic | openai | local
  model: gemini-2.5-pro     # reasoning phases (plan/edit)
  fast_model: gemini-2.5-flash  # cheaper phases (localization)
  temperature: 0.0

budgets:
  max_iters: 8              # edit ⇄ validate rounds
  wall_clock_seconds: 1200

retrieval:
  use_embeddings: false     # enable for hard-to-localise issues

sandbox:
  use_docker: false
```

### Per-project profile (e.g. `config/projects/cobra.yaml`)

```yaml
name: cobra
repo: spf13/cobra
default_branch: main
commands:
  build: [go, build, ./...]
  test_all: [go, test, -v, -count=1, ./...]
  test_scoped: [go, test, -v, -count=1, "{packages}"]
  vet: [go, vet, ./...]
  fmt: [goimports, -w, "{files}"]
  lint: [golangci-lint, run, --timeout=3m]
conventions:
  commit_style: conventional
  tests: table-driven
  dependencies: minimal
  notes_file: CONTRIBUTING.md
scope_gate:
  max_files: 8
  max_changed_lines: 250
  forbid_patterns: [crypto, security, release/]
```

---

## Development

```bash
uv sync --extra dev          # adds pytest, ruff, mypy

uv run pytest tests/ -v      # run tests (16 unit tests)
uv run ruff check src/       # lint
uv run ruff format src/      # format
```

---

## Run Artifacts

Every run produces a self-contained, reviewable record under `runs/<run-id>/`:

| File | Contents |
|---|---|
| `trace.jsonl` | Ordered log of every phase, prompt, tool call, and result |
| `localization.md` | Selected files and LLM's justification for each |
| `plan.md` | Structured change plan and scope-gate decision |
| `changes.diff` | The final unified diff **(core deliverable)** |
| `validation.log` | Full build/test/vet output |
| `pr.md` | Generated PR title and body |

---

## Extensibility

- **New project** → `config/projects/<name>.yaml`. Zero code changes.
- **New tool** → implement a function in `src/go_contributor/tools/`, register with `ToolSpec`. Available to the agent immediately.
- **New LLM provider** → implement `chat` + `structured` + `tool_loop` in `src/go_contributor/llm/`, add a case to `create_client`.
- **Embeddings retrieval** → set `use_embeddings: true` in settings (hook exists in retrieval layer).

---

## Safety & Scope Guardrails

- **Scope gate** — rejects plans exceeding file/line limits or matching forbidden patterns (auth, crypto, release tooling).
- **Bounded loops** — hard `max_iters` and wall-clock budget prevent runaway costs.
- **No secret leakage** — API keys live in `.env` (gitignored) and never appear in diffs or artifacts.
- **Sandboxed execution** — Docker mode runs Go tools inside a container; the agent cannot touch the host outside the workspace.

---

## License

MIT

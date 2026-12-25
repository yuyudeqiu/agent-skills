---
name: kb-save
description: Save one atomic, reusable Markdown note (domain rule, troubleshooting solution, design decision, or ops guide) into a configured local knowledge base when the user explicitly requests saving or recording it.
---

# kb-save

Save reusable knowledge as one atomic Markdown note ("one file, one topic", no raw chat dumps). Trigger **only when explicitly requested** by the user.

## 0. Resolve Configuration

Locate `scripts/kb.py` relative to the resolved (symlink-followed) directory of this `SKILL.md` (`../scripts/kb.py`). Run:

```bash
python3 <kb_py> resolve --cwd .
```

If `kb.py` is unavailable, resolve paths via `~/.config/agent-kb/config.json` (or `AGENT_KB_CONFIG`) → `KB_WORK_DIR` / `KB_PERSONAL_DIR` → `~/kb-work` / `~/kb-personal`, and read `<kb_root>/.kb.json` if present.

## Mandatory 4-Step Workflow

### Step 1: Pick Target KB, Namespace & Category

- Target KB: choose from configured `kbs` (e.g., `work` for company/product knowledge, `personal` for portable knowledge).
- Namespace (for `products-and-shared` layouts):
  1. `AGENTS.md` `kb_target:` declaration (e.g., `work/products/<name>` or `work/shared`)
  2. `repo_rules` match or existing directory under `<kb>/<products_dir>/`
  3. Ask the user if still ambiguous.
- Category subdir: pick from the target KB's `categories` in `.kb.json` (defaults: `domain`, `solutions`, `decisions`, `ops`). Match `type` accordingly.
- If embedding local images, follow the KB's `assets_pattern` (e.g., `{doc_stem}.assets/`).

### Step 2: Deduplicate Before Writing

Run `python3 <kb_py> dedup "<title or keywords>" --kb <id> --target <relative-dir>` (or search with `rg`).

- **Similar note exists**: default to proposing an **update/merge** into the existing file (add new scenario, refresh `versions`/`updated`, or mark old conclusion `status: superseded`/`deprecated`).
- **No similar note exists**: draft a new note using the matching template under `../templates/` if available.

### Step 3: Deterministic Secret Scan

Pipe the draft through:

```bash
python3 <kb_py> scan-secrets
```

Never write plaintext passwords, API keys, tokens, bearer strings, cookies, private keys, or sensitive production credentials. Replace with placeholders such as `$ENV_VAR_NAME`. Fix every finding before Step 4.

### Step 4: Confirm & Write

1. Present:
   - Target file path (new vs. merge/update)
   - Concise summary (frontmatter + key bullet points)
   - Any dedup match or secret redaction performed
2. Wait for user confirmation before writing (unless explicitly told to write directly).
3. Keep frontmatter clean and free of task-tracking fields (`deadline`, `progress`, `priority`, `Done`):

```yaml
---
product: <product-or-shared>
type: <category-type>
status: active | deprecated | superseded
versions:
  - ">=1.0"
tags:
  - keyword
updated: YYYY-MM-DD
---
```

Keep `versions` as a YAML list (supports ranges or `"通用"`; omit if unknown).
4. Only remind the user about `git commit` if `resolve` reports `is_git: true` for the target KB.

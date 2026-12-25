---
name: kb-recall
description: Search and cite relevant notes from local Markdown knowledge bases before answering domain-specific, cross-module, upgrade, architecture, or non-trivial troubleshooting questions. Works with any configured KB layout, categories, and editor.
---

# kb-recall

Retrieve targeted, high-signal notes from configured local Markdown knowledge bases without scanning whole directories.

## 1. Resolve Context & Search (Prefer Helper Script)

Locate `scripts/kb.py` relative to the resolved (symlink-followed) directory of this `SKILL.md` (`../scripts/kb.py`).

1. Run `python3 <kb_py> resolve --cwd .` to inspect configured KBs, matched namespace (from `AGENTS.md` `kb_target:`, `repo_rules`, or product dir name), `categories`, `exclude_globs`, and `assets_pattern`.
2. Run `python3 <kb_py> search "<short keywords>"` (optionally pass `--kb <id>` or `--namespace <ns>`).
   - Prefer short identifiers, error codes, or 1–2 core terms over long sentences.
   - Automatically honors each KB's `exclude_globs` and skips `*.assets/**`, `.obsidian/**`, `.quiet/**`, `.git/**`, `*.bak*`.
   - Ranks `active` notes ahead of `deprecated` / `superseded` notes.
3. **Avoid synonym blind spots**: if `search` returns 0–1 weak hits, try 1–2 English/Chinese synonyms **and/or** run `python3 <kb_py> list --kb <id> --namespace <ns>` to scan note paths, `status`, `versions`, and `tags` before concluding nothing exists.

If `kb.py` is unavailable, resolve paths in order (`AGENT_KB_CONFIG` / `~/.config/agent-kb/config.json` → `KB_WORK_DIR` / `KB_PERSONAL_DIR` → `~/kb-work` / `~/kb-personal`), respect `<kb_root>/.kb.json` if present, and search with `rg -n -i --glob '*.md'` while excluding `*.assets/**`, inbox/daily/archive/hidden/backup directories.

If a KB MCP tool (such as Basic Memory) is actively enabled in this session, you may prefer it over local `rg`.

## 2. Scope Priority

1. Matched product namespace (e.g., `<kb>/products/<product>/`)
2. Shared scope within the same KB (e.g., `<kb>/shared/`)
3. Lower-priority / personal KBs (only for portable, general technical topics)

## 3. Read Minimally & Cite

- Check matched filenames and snippets first; read only the relevant note or section.
- Check YAML frontmatter (`status`, `versions`, `updated`) before relying on a conclusion.
- In your answer, briefly cite the matched file path(s), `status`, and `versions` (when version-specific).
- If a note is `deprecated` or `superseded`, warn the user explicitly and treat it as historical context only.

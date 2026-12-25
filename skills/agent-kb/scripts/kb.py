#!/usr/bin/env python3
"""Zero-dependency helper CLI for generic Markdown knowledge base skills.

Subcommands:
  resolve [--cwd PATH]
  list [--cwd PATH] [--kb ID] [--namespace NS] [--limit N]
  search <query> [--kb ID] [--namespace NS] [--limit N]
  dedup <keywords> --kb ID [--target REL_DIR] [--limit N]
  scan-secrets [FILE]
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

DEFAULT_CONFIG_PATH = Path("~/.config/agent-kb/config.json").expanduser()

DEFAULT_CATEGORIES: dict[str, str] = {
    "domain": "Domain rules, concepts, invariants, and core flows",
    "solutions": "Troubleshooting, root causes, upgrade pitfalls, and FAQ",
    "decisions": "Design proposals, trade-offs, and technical evaluations",
    "ops": "Build/release steps, deployment/ops runbooks, and integration guides",
}

DEFAULT_EXCLUDES: list[str] = [
    "*.assets/**",
    ".assets/**",
    ".obsidian/**",
    ".quiet/**",
    ".trash/**",
    ".git/**",
    "*.bak*",
]

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("private_key", re.compile(r"BEGIN (?:RSA |OPENSSH |EC |DSA |ENCRYPTED )?PRIVATE KEY")),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
    ("openai_like_key", re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("bearer_token", re.compile(r"(?i)bearer\s+[A-Za-z0-9_\-\.=]{20,}")),
    (
        "password_assignment",
        re.compile(r"""(?i)(?:password|passwd|pwd)\s*[:=]\s*["']?(?!\$|<|\{)[^\s"'`]{4,}"""),
    ),
    (
        "secret_assignment",
        re.compile(r"""(?i)(?:api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret|secret[_-]?key|token)\s*[:=]\s*["']?(?!\$|<|\{)[A-Za-z0-9_\-\.=]{12,}"""),
    ),
]


def expand(p: str) -> Path:
    return Path(os.path.expandvars(p)).expanduser()


def load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def load_registry() -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]], str]:
    cfg_path = expand(os.environ.get("AGENT_KB_CONFIG", str(DEFAULT_CONFIG_PATH)))
    cfg = load_json(cfg_path)
    source = str(cfg_path) if cfg else "env-or-defaults"

    kbs: dict[str, dict[str, Any]] = {}
    if isinstance(cfg.get("kbs"), dict):
        for kb_id, meta in cfg["kbs"].items():
            if isinstance(meta, dict) and meta.get("path"):
                kbs[kb_id] = dict(meta)
    else:
        # Backward compatibility with flat work_dir/personal_dir config or env vars
        work_path = os.environ.get("KB_WORK_DIR") or cfg.get("work_dir") or "~/kb-work"
        personal_path = os.environ.get("KB_PERSONAL_DIR") or cfg.get("personal_dir") or "~/kb-personal"
        kbs["work"] = {"path": work_path, "scope": "work", "priority": 1}
        kbs["personal"] = {"path": personal_path, "scope": "personal", "priority": 2}
        if cfg.get("exclude_globs"):
            kbs["work"]["exclude_globs"] = cfg["exclude_globs"]
        if cfg.get("subdirs"):
            kbs["work"]["categories"] = {s: DEFAULT_CATEGORIES.get(s, s) for s in cfg["subdirs"]}

    # Allow env var overrides for work/personal even when kbs map exists
    if os.environ.get("KB_WORK_DIR") and "work" in kbs:
        kbs["work"]["path"] = os.environ["KB_WORK_DIR"]
    if os.environ.get("KB_PERSONAL_DIR") and "personal" in kbs:
        kbs["personal"]["path"] = os.environ["KB_PERSONAL_DIR"]

    repo_rules: list[dict[str, Any]] = []
    if isinstance(cfg.get("repo_rules"), list):
        repo_rules = [r for r in cfg["repo_rules"] if isinstance(r, dict)]
    elif isinstance(cfg.get("product_aliases"), dict):
        for alias, product in cfg["product_aliases"].items():
            repo_rules.append({"match": f"*{alias}*", "kb": "work", "namespace": f"products/{product}"})

    return kbs, repo_rules, source


def load_kb_meta(kb_id: str, reg_meta: dict[str, Any]) -> dict[str, Any]:
    root = expand(str(reg_meta["path"]))
    dot = load_json(root / ".kb.json")
    excludes = list(dict.fromkeys([
        *DEFAULT_EXCLUDES,
        *(reg_meta.get("exclude_globs") or []),
        *(dot.get("exclude_globs") or []),
    ]))
    categories = dot.get("categories") or reg_meta.get("categories") or DEFAULT_CATEGORIES
    if isinstance(categories, list):
        categories = {c: DEFAULT_CATEGORIES.get(c, c) for c in categories}
    return {
        "id": kb_id,
        "name": dot.get("name", kb_id),
        "path": str(root),
        "exists": root.is_dir(),
        "is_git": (root / ".git").exists(),
        "scope": reg_meta.get("scope", kb_id),
        "priority": int(reg_meta.get("priority", 10)),
        "layout": dot.get("layout", reg_meta.get("layout", "products-and-shared" if (root / "products").is_dir() else "flat")),
        "products_dir": dot.get("products_dir", "products"),
        "shared_dir": dot.get("shared_dir", "shared"),
        "categories": categories,
        "exclude_globs": excludes,
        "assets_pattern": dot.get("assets_pattern", reg_meta.get("assets_pattern", "{doc_stem}.assets")),
        "frontmatter": dot.get("frontmatter", {}),
    }


def detect_git_repo(cwd: Path) -> tuple[Path | None, str | None]:
    try:
        top = subprocess.check_output(
            ["git", "-C", str(cwd), "rev-parse", "--show-toplevel"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        p = Path(top)
        return p, p.name
    except Exception:
        return None, cwd.name


def read_agents_kb_target(repo_root: Path | None) -> str | None:
    if not repo_root:
        return None
    agents = repo_root / "AGENTS.md"
    if not agents.is_file():
        return None
    text = agents.read_text(encoding="utf-8", errors="ignore")
    m = re.search(r"(?im)\bkb_target\s*:\s*`?([A-Za-z0-9_./\-]+)`?", text)
    return m.group(1).strip() if m else None


def resolve_match(
    kbs: list[dict[str, Any]],
    repo_rules: list[dict[str, Any]],
    repo_root: Path | None,
    repo_name: str | None,
) -> dict[str, Any] | None:
    # 1. AGENTS.md explicit declaration
    target = read_agents_kb_target(repo_root)
    if target:
        parts = target.split("/", 1)
        if parts[0] in {k["id"] for k in kbs}:
            return {"source": "AGENTS.md", "kb": parts[0], "namespace": parts[1] if len(parts) > 1 else ""}
        return {"source": "AGENTS.md", "kb": kbs[0]["id"] if kbs else "work", "namespace": target}

    # 2. repo_rules glob matching
    if repo_name:
        low_name = repo_name.lower()
        for rule in repo_rules:
            patterns = str(rule.get("match", "")).split("|")
            if any(fnmatch.fnmatch(low_name, pat.strip().lower()) for pat in patterns if pat.strip()):
                return {
                    "source": "repo_rules",
                    "kb": rule.get("kb", "work"),
                    "namespace": rule.get("namespace", ""),
                }

    # 3. Direct match against existing <kb>/<products_dir>/*
    if repo_name:
        low_name = repo_name.lower()
        for kb in kbs:
            if not kb["exists"] or kb["layout"] != "products-and-shared":
                continue
            prod_root = Path(kb["path"]) / kb["products_dir"]
            if not prod_root.is_dir():
                continue
            for entry in sorted(prod_root.iterdir()):
                if entry.is_dir() and entry.name.lower() == low_name:
                    return {
                        "source": "products_dir",
                        "kb": kb["id"],
                        "namespace": f"{kb['products_dir']}/{entry.name}",
                    }
    return None


def is_excluded(rel_posix: str, exclude_globs: list[str]) -> bool:
    parts = rel_posix.split("/")
    for pat in exclude_globs:
        pat_norm = pat.rstrip("/")
        if fnmatch.fnmatch(rel_posix, pat_norm) or fnmatch.fnmatch(rel_posix, pat):
            return True
        # Match directory prefix patterns like "archive/**" or "*.assets/**"
        if pat.endswith("/**"):
            prefix_pat = pat[:-3]
            if any(fnmatch.fnmatch(part, prefix_pat) for part in parts[:-1]):
                return True
            if rel_posix.startswith(prefix_pat + "/"):
                return True
        # Match basename patterns like "*.bak*"
        if "/" not in pat and fnmatch.fnmatch(parts[-1], pat):
            return True
    return False


def parse_frontmatter(text: str) -> dict[str, Any]:
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---", 4)
    if end == -1:
        return {}
    data: dict[str, Any] = {}
    cur_key: str | None = None
    for line in text[4:end].splitlines():
        if not line.strip() or line.strip().startswith("#"):
            continue
        if re.match(r"^\s*-\s+", line) and cur_key:
            val = re.sub(r"^\s*-\s+", "", line).strip().strip('"').strip("'")
            if not isinstance(data.get(cur_key), list):
                data[cur_key] = []
            data[cur_key].append(val)
        elif ":" in line and not line.startswith((" ", "\t")):
            k, v = line.split(":", 1)
            k, v = k.strip(), v.strip()
            cur_key = k
            if v == "":
                data[k] = []
            elif v.startswith("[") and v.endswith("]"):
                inner = v[1:-1].strip()
                data[k] = [x.strip().strip('"').strip("'") for x in inner.split(",") if x.strip()] if inner else []
            else:
                data[k] = v.strip('"').strip("'")
    return data


def status_rank(status: str) -> int:
    return {"active": 0, "": 1, "superseded": 2, "deprecated": 3}.get(status.lower(), 1)


def iter_md_files(search_root: Path, kb_root: Path, excludes: list[str]) -> list[Path]:
    if not search_root.is_dir():
        return []
    out: list[Path] = []
    for dp, dn, fn in os.walk(search_root):
        rel_dir = Path(dp).relative_to(kb_root).as_posix()
        # Prune excluded directories early
        kept_dn = []
        for d in sorted(dn):
            child_rel = f"{rel_dir}/{d}" if rel_dir != "." else d
            if not is_excluded(child_rel + "/dummy.md", excludes):
                kept_dn.append(d)
        dn[:] = kept_dn
        for f in sorted(fn):
            if not f.endswith(".md"):
                continue
            p = Path(dp) / f
            rel = p.relative_to(kb_root).as_posix()
            if not is_excluded(rel, excludes):
                out.append(p)
    return out


def cmd_resolve(args: argparse.Namespace) -> int:
    kbs_raw, repo_rules, source = load_registry()
    kbs = sorted(
        (load_kb_meta(kid, meta) for kid, meta in kbs_raw.items()),
        key=lambda x: x["priority"],
    )
    cwd = expand(args.cwd).resolve()
    repo_root, repo_name = detect_git_repo(cwd)
    match = resolve_match(kbs, repo_rules, repo_root, repo_name)
    print(json.dumps({
        "config_source": source,
        "has_rg": shutil.which("rg") is not None,
        "cwd": str(cwd),
        "repo_root": str(repo_root) if repo_root else None,
        "repo_name": repo_name,
        "active_match": match,
        "kbs": kbs,
    }, ensure_ascii=False, indent=2))
    return 0


def run_search_in_dir(
    query: str,
    kb: dict[str, Any],
    search_root: Path,
    tier: str,
) -> list[dict[str, Any]]:
    kb_root = Path(kb["path"])
    if not search_root.is_dir():
        return []
    rg = shutil.which("rg")
    terms = [t for t in query.split() if t]
    hits: dict[Path, list[str]] = {}

    if rg:
        cmd = [rg, "-n", "-i", "--max-count", "3", "--glob", "*.md"]
        for g in kb["exclude_globs"]:
            cmd.extend(["--glob", f"!{g}"])
        cmd.extend(["-F", query, str(search_root)])
        proc = subprocess.run(cmd, cwd=str(kb_root), capture_output=True, text=True)
        if proc.returncode == 0:
            for line in proc.stdout.splitlines():
                parts = line.split(":", 2)
                if len(parts) == 3:
                    hits.setdefault(Path(parts[0]), []).append(f"L{parts[1]}: {parts[2].strip()[:140]}")
        # If literal phrase had no match and query has multiple words, match all words
        if not hits and len(terms) > 1:
            pattern = "|".join(re.escape(t) for t in terms)
            cmd = [rg, "-n", "-i", "--max-count", "3", "--glob", "*.md"]
            for g in kb["exclude_globs"]:
                cmd.extend(["--glob", f"!{g}"])
            cmd.extend([pattern, str(search_root)])
            proc = subprocess.run(cmd, cwd=str(kb_root), capture_output=True, text=True)
            if proc.returncode == 0:
                for line in proc.stdout.splitlines():
                    parts = line.split(":", 2)
                    if len(parts) == 3:
                        hits.setdefault(Path(parts[0]), []).append(f"L{parts[1]}: {parts[2].strip()[:140]}")
    else:
        for p in iter_md_files(search_root, kb_root, kb["exclude_globs"]):
            txt = p.read_text(encoding="utf-8", errors="ignore")
            low = txt.lower()
            if query.lower() in low or (len(terms) > 1 and all(t.lower() in low for t in terms)):
                snippets = []
                for idx, line in enumerate(txt.splitlines(), 1):
                    if any(t.lower() in line.lower() for t in terms):
                        snippets.append(f"L{idx}: {line.strip()[:140]}")
                        if len(snippets) >= 3:
                            break
                hits[p] = snippets

    results = []
    for p, snippets in hits.items():
        rel_posix = p.relative_to(kb_root).as_posix()
        if is_excluded(rel_posix, kb["exclude_globs"]):
            continue
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            txt = ""
        fm = parse_frontmatter(txt)
        status = str(fm.get("status", ""))
        results.append({
            "kb": kb["id"],
            "tier": tier,
            "path": str(p),
            "rel_path": rel_posix,
            "status": status or "unknown",
            "type": fm.get("type", ""),
            "versions": fm.get("versions", []),
            "updated": fm.get("updated", ""),
            "snippets": snippets,
            "_rank": (0 if tier == "namespace" else 1 if tier == "shared" else 2, status_rank(status)),
        })
    return results


def cmd_list(args: argparse.Namespace) -> int:
    kbs_raw, repo_rules, _ = load_registry()
    kbs = sorted(
        (load_kb_meta(kid, meta) for kid, meta in kbs_raw.items()),
        key=lambda x: x["priority"],
    )
    kb_map = {k["id"]: k for k in kbs}
    repo_root, repo_name = detect_git_repo(expand(args.cwd).resolve())
    match = resolve_match(kbs, repo_rules, repo_root, repo_name)

    targets: list[tuple[dict[str, Any], Path]] = []
    if args.kb:
        if args.kb not in kb_map:
            print(json.dumps({"error": f"unknown kb: {args.kb}"}), file=sys.stderr)
            return 1
        kb = kb_map[args.kb]
        root = Path(kb["path"])
        targets.append((kb, root / args.namespace if args.namespace else root))
    elif match and match["kb"] in kb_map:
        kb = kb_map[match["kb"]]
        root = Path(kb["path"])
        if match["namespace"]:
            targets.append((kb, root / match["namespace"]))
        elif args.namespace:
            targets.append((kb, root / args.namespace))
        else:
            targets.append((kb, root))
    else:
        for kb in kbs:
            if kb["exists"]:
                targets.append((kb, Path(kb["path"])))

    items: list[dict[str, Any]] = []
    for kb, sroot in targets:
        kb_root = Path(kb["path"])
        for p in iter_md_files(sroot, kb_root, kb["exclude_globs"]):
            try:
                head = p.read_text(encoding="utf-8", errors="ignore")[:1500]
            except Exception:
                head = ""
            fm = parse_frontmatter(head)
            status = str(fm.get("status", ""))
            items.append({
                "kb": kb["id"],
                "rel_path": p.relative_to(kb_root).as_posix(),
                "status": status or "unknown",
                "type": fm.get("type", ""),
                "versions": fm.get("versions", []),
                "tags": fm.get("tags", []),
                "updated": fm.get("updated", ""),
                "_rank": (kb["priority"], status_rank(status)),
            })

    items.sort(key=lambda x: (x["_rank"], x["rel_path"]))
    total = len(items)
    trimmed = []
    for it in items[: args.limit]:
        it.pop("_rank", None)
        trimmed.append(it)

    print(json.dumps({
        "match": match,
        "count": total,
        "notes": trimmed,
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    kbs_raw, repo_rules, _ = load_registry()
    kbs = sorted(
        (load_kb_meta(kid, meta) for kid, meta in kbs_raw.items()),
        key=lambda x: x["priority"],
    )
    kb_map = {k["id"]: k for k in kbs}
    repo_root, repo_name = detect_git_repo(expand(args.cwd).resolve())
    match = resolve_match(kbs, repo_rules, repo_root, repo_name)

    scopes: list[tuple[dict[str, Any], Path, str]] = []
    if args.kb:
        if args.kb not in kb_map:
            print(json.dumps({"error": f"unknown kb: {args.kb}"}), file=sys.stderr)
            return 1
        kb = kb_map[args.kb]
        root = Path(kb["path"])
        if args.namespace:
            scopes.append((kb, root / args.namespace, "namespace"))
        else:
            scopes.append((kb, root, "kb"))
    else:
        if match and match["kb"] in kb_map:
            mkb = kb_map[match["kb"]]
            mroot = Path(mkb["path"])
            if match["namespace"]:
                scopes.append((mkb, mroot / match["namespace"], "namespace"))
            if mkb["layout"] == "products-and-shared":
                scopes.append((mkb, mroot / mkb["shared_dir"], "shared"))
        for kb in kbs:
            if not kb["exists"]:
                continue
            if not any(s[0]["id"] == kb["id"] and s[2] == "kb" for s in scopes):
                scopes.append((kb, Path(kb["path"]), "fallback"))

    seen_paths: set[str] = set()
    all_results: list[dict[str, Any]] = []
    for kb, sroot, tier in scopes:
        for item in run_search_in_dir(args.query, kb, sroot, tier):
            if item["path"] in seen_paths:
                continue
            seen_paths.add(item["path"])
            all_results.append(item)

    all_results.sort(key=lambda x: (x["_rank"], x["rel_path"]))
    trimmed = []
    for r in all_results[: args.limit]:
        r.pop("_rank", None)
        trimmed.append(r)

    print(json.dumps({
        "query": args.query,
        "match": match,
        "count": len(all_results),
        "results": trimmed,
    }, ensure_ascii=False, indent=2))
    return 0


def tokenize(text: str) -> set[str]:
    # Split ASCII words + 2-char Chinese n-grams for lightweight fuzzy overlap
    tokens = set(re.findall(r"[a-z0-9_\-\.]{2,}", text.lower()))
    for block in re.findall(r"[\u4e00-\u9fff]{2,}", text):
        tokens.add(block)
        for i in range(len(block) - 1):
            tokens.add(block[i : i + 2])
    return tokens


def cmd_dedup(args: argparse.Namespace) -> int:
    kbs_raw, _, _ = load_registry()
    if args.kb not in kbs_raw:
        print(json.dumps({"error": f"unknown kb: {args.kb}"}), file=sys.stderr)
        return 1
    kb = load_kb_meta(args.kb, kbs_raw[args.kb])
    kb_root = Path(kb["path"])
    search_root = kb_root / args.target if args.target else kb_root
    q_tokens = tokenize(args.keywords)

    scored = []
    for p in iter_md_files(search_root, kb_root, kb["exclude_globs"]):
        txt = p.read_text(encoding="utf-8", errors="ignore")
        headings = " ".join(re.findall(r"^#{1,3}\s+(.+)$", txt, re.M))
        title_tokens = tokenize(p.stem + " " + headings)
        body_tokens = tokenize(txt[:2000])
        title_hit = len(q_tokens & title_tokens)
        body_hit = len(q_tokens & body_tokens)
        score = title_hit * 3 + body_hit
        if score > 0:
            fm = parse_frontmatter(txt)
            scored.append({
                "score": score,
                "path": str(p),
                "rel_path": p.relative_to(kb_root).as_posix(),
                "status": fm.get("status", "unknown"),
                "versions": fm.get("versions", []),
                "updated": fm.get("updated", ""),
            })

    scored.sort(key=lambda x: -x["score"])
    print(json.dumps({
        "keywords": args.keywords,
        "target": str(search_root),
        "candidates": scored[: args.limit],
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_scan_secrets(args: argparse.Namespace) -> int:
    if args.file:
        text = Path(args.file).read_text(encoding="utf-8", errors="ignore")
    else:
        text = sys.stdin.read()

    findings = []
    for idx, line in enumerate(text.splitlines(), 1):
        for kind, pat in SECRET_PATTERNS:
            if pat.search(line):
                findings.append({"line": idx, "kind": kind})

    print(json.dumps({"ok": len(findings) == 0, "findings": findings}, ensure_ascii=False, indent=2))
    return 0 if not findings else 2


def main() -> int:
    parser = argparse.ArgumentParser(description="Generic Markdown KB helper CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_res = sub.add_parser("resolve", help="Resolve active KB and namespace")
    p_res.add_argument("--cwd", default=".")
    p_res.set_defaults(func=cmd_resolve)

    p_lst = sub.add_parser("list", help="List note index (path, status, versions, tags)")
    p_lst.add_argument("--cwd", default=".")
    p_lst.add_argument("--kb", default=None)
    p_lst.add_argument("--namespace", default=None)
    p_lst.add_argument("--limit", type=int, default=200)
    p_lst.set_defaults(func=cmd_list)

    p_srch = sub.add_parser("search", help="Search KBs with exclude_globs and status ranking")
    p_srch.add_argument("query")
    p_srch.add_argument("--cwd", default=".")
    p_srch.add_argument("--kb", default=None)
    p_srch.add_argument("--namespace", default=None)
    p_srch.add_argument("--limit", type=int, default=10)
    p_srch.set_defaults(func=cmd_search)

    p_ded = sub.add_parser("dedup", help="Find similar existing notes before writing")
    p_ded.add_argument("keywords")
    p_ded.add_argument("--kb", required=True)
    p_ded.add_argument("--target", default="")
    p_ded.add_argument("--limit", type=int, default=8)
    p_ded.set_defaults(func=cmd_dedup)

    p_sec = sub.add_parser("scan-secrets", help="Scan draft text or file for secrets")
    p_sec.add_argument("file", nargs="?")
    p_sec.set_defaults(func=cmd_scan_secrets)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

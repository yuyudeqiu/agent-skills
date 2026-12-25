#!/usr/bin/env bash
set -euo pipefail

# Idempotent symlink installer for any SKILL.md under ./skills/ (supports flat or grouped suites).
# Never overwrites an existing non-symlink directory or file unless --backup is given.

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SKILLS_ROOT="${REPO_ROOT}/skills"

TARGETS="agents"
SUITE=""
BACKUP=0
DRY_RUN=0

usage() {
  cat <<'EOF'
Usage: scripts/install.sh [options]

Options:
  --targets LIST   Comma-separated target names (default: agents)
                   Supported: agents, codex, gemini, antigravity-cli, workbuddy, all
  --suite NAME     Only install skills under skills/<NAME>/
  --backup         Move conflicting non-symlink target to <path>.bak.<timestamp>
  --dry-run        Print planned actions without making changes
  -h, --help       Show this help

Target directories:
  agents           ~/.agents/skills
  codex            ~/.codex/skills
  gemini           ~/.gemini/config/skills
  antigravity-cli  ~/.gemini/antigravity-cli/skills
  workbuddy        ~/.workbuddy/skills
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --targets)
      TARGETS="${2:-}"
      shift 2
      ;;
    --suite)
      SUITE="${2:-}"
      shift 2
      ;;
    --backup)
      BACKUP=1
      shift
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

SEARCH_ROOT="${SKILLS_ROOT}"
if [[ -n "${SUITE}" ]]; then
  SEARCH_ROOT="${SKILLS_ROOT}/${SUITE}"
fi

if [[ ! -d "${SEARCH_ROOT}" ]]; then
  echo "Error: skills directory not found: ${SEARCH_ROOT}" >&2
  exit 1
fi

target_dir_for() {
  case "$1" in
    agents)          echo "${HOME}/.agents/skills" ;;
    codex)           echo "${HOME}/.codex/skills" ;;
    gemini)          echo "${HOME}/.gemini/config/skills" ;;
    antigravity-cli) echo "${HOME}/.gemini/antigravity-cli/skills" ;;
    workbuddy)       echo "${HOME}/.workbuddy/skills" ;;
    *)
      echo "Error: unknown target '$1'" >&2
      exit 1
      ;;
  esac
}

if [[ "${TARGETS}" == "all" ]]; then
  TARGET_LIST=(agents codex gemini antigravity-cli workbuddy)
else
  IFS=',' read -r -a TARGET_LIST <<< "${TARGETS}"
fi

# Discover every directory (depth 1..2) containing SKILL.md
SKILL_DIRS=()
while IFS= read -r skill_file; do
  SKILL_DIRS+=("$(dirname "${skill_file}")")
done < <(find "${SEARCH_ROOT}" -mindepth 2 -maxdepth 3 -name 'SKILL.md' -type f | sort)

if [[ "${#SKILL_DIRS[@]}" -eq 0 ]]; then
  echo "Error: no SKILL.md files found under ${SEARCH_ROOT}" >&2
  exit 1
fi

STAMP="$(date +%Y%m%d%H%M%S)"
linked=0
unchanged=0
skipped=0

link_one() {
  local src="$1"
  local dest="$2"
  local dest_parent
  dest_parent="$(dirname "${dest}")"

  if [[ ! -d "${dest_parent}" ]]; then
    if [[ "${DRY_RUN}" -eq 1 ]]; then
      echo "[dry-run] mkdir -p ${dest_parent}"
    else
      mkdir -p "${dest_parent}"
    fi
  fi

  if [[ -L "${dest}" ]]; then
    local current
    current="$(readlink "${dest}")"
    if [[ "${current}" == "${src}" ]]; then
      echo "[ok]      ${dest} -> ${src} (already linked)"
      unchanged=$((unchanged + 1))
      return 0
    fi
    if [[ "${DRY_RUN}" -eq 1 ]]; then
      echo "[dry-run] ln -snf ${src} ${dest} (was -> ${current})"
    else
      ln -snf "${src}" "${dest}"
      echo "[update]  ${dest} -> ${src} (was -> ${current})"
    fi
    linked=$((linked + 1))
    return 0
  fi

  if [[ -e "${dest}" ]]; then
    if [[ "${BACKUP}" -eq 1 ]]; then
      local bak="${dest}.bak.${STAMP}"
      if [[ "${DRY_RUN}" -eq 1 ]]; then
        echo "[dry-run] mv ${dest} ${bak}"
        echo "[dry-run] ln -s ${src} ${dest}"
      else
        mv "${dest}" "${bak}"
        ln -s "${src}" "${dest}"
        echo "[backup]  moved ${dest} -> ${bak}"
        echo "[link]    ${dest} -> ${src}"
      fi
      linked=$((linked + 1))
    else
      echo "[skip]    ${dest} exists and is not a symlink (use --backup to replace)" >&2
      skipped=$((skipped + 1))
    fi
    return 0
  fi

  if [[ "${DRY_RUN}" -eq 1 ]]; then
    echo "[dry-run] ln -s ${src} ${dest}"
  else
    ln -s "${src}" "${dest}"
    echo "[link]    ${dest} -> ${src}"
  fi
  linked=$((linked + 1))
}

for target in "${TARGET_LIST[@]}"; do
  target="$(echo "${target}" | xargs)"
  [[ -z "${target}" ]] && continue
  dest_root="$(target_dir_for "${target}")"
  echo "==> Target: ${target} (${dest_root})"
  for skill_dir in "${SKILL_DIRS[@]}"; do
    skill_name="$(basename "${skill_dir}")"
    link_one "${skill_dir}" "${dest_root}/${skill_name}"
  done
done

echo "Done. linked=${linked} unchanged=${unchanged} skipped=${skipped}"

#!/usr/bin/env bash
# Install bundled skills (copy to ~/.agents/skills and symlink for Claude, Codex, and Antigravity).
set -euo pipefail

usage() {
    cat <<'EOF'
Usage: utils/sync-skills.sh [--dry-run|-n] [--help|-h]

Copy each skill under skills/<name>/ into ~/.agents/skills/<name> and symlink it
for Claude (~/.claude/skills), Codex (~/.codex/skills), and Antigravity
(~/.gemini/config/skills).
EOF
}

dry_run=false
while [[ $# -gt 0 ]]; do
    case "$1" in
        -n|--dry-run)
            dry_run=true
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
skill_root="$repo/skills"
agents_dir="$HOME/.agents/skills"
claude_dir="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills"
codex_dir="${CODEX_HOME:-$HOME/.codex}/skills"
agy_dir="${GEMINI_CONFIG_DIR:-$HOME/.gemini/config}/skills"

link_agent() {
    local target="$1"
    local dir="$2"
    local name="$3"
    local link_path="$dir/$name"
    if [[ -L "$link_path" || -e "$link_path" ]]; then
        rm -rf "${dir:?}/${name:?}"
    fi
    ln -s "$target" "$link_path"
}

if [[ "$dry_run" == false ]]; then
    mkdir -p "$agents_dir" "$claude_dir" "$codex_dir" "$agy_dir"
fi

count=0
for src in "$skill_root"/*; do
    [[ -d "$src" && -f "$src/SKILL.md" ]] || continue
    name="$(basename "$src")"
    count=$((count + 1))

    if [[ "$claude_dir" == "$HOME/.claude/skills" ]]; then
        claude_target="../../.agents/skills/$name"
    else
        claude_target="$agents_dir/$name"
    fi

    if [[ "$dry_run" == true ]]; then
        printf '[dry-run] Would install skill %s -> %s (links: claude=%s, codex=%s, agy=%s)\n' \
            "$name" "$agents_dir/$name" "$claude_target" "$agents_dir/$name" "$agents_dir/$name"
        continue
    fi

    staging="$(mktemp -d "${agents_dir}/.${name}.XXXXXX")"
    cp -R "$src/." "$staging/"
    find "$staging" -type f -name '*.pyc' -delete
    find "$staging" -type d -name '__pycache__' -empty -delete
    if [[ -L "$agents_dir/$name" || -e "$agents_dir/$name" ]]; then
        rm -rf "${agents_dir:?}/${name:?}"
    fi
    mv "$staging" "$agents_dir/$name"

    link_agent "$claude_target" "$claude_dir" "$name"
    link_agent "$agents_dir/$name" "$codex_dir" "$name"
    link_agent "$agents_dir/$name" "$agy_dir" "$name"
    printf 'Installed skill %s -> %s\n' "$name" "$agents_dir/$name"
done

if [[ "$count" -eq 0 ]]; then
    echo "No skills found under $skill_root" >&2
    exit 1
fi

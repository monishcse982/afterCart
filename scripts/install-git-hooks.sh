#!/usr/bin/env bash
set -euo pipefail

repo_root=$(git -C "$(dirname "$0")/.." rev-parse --show-toplevel)
cd "$repo_root"
hooks_dir=$(git rev-parse --git-path hooks)
mkdir -p "$hooks_dir"

for hook in pre-commit pre-push; do
    source_hook="$repo_root/.githooks/$hook"
    installed_hook="$hooks_dir/$hook"
    if [[ -f "$installed_hook" ]] && ! cmp -s "$source_hook" "$installed_hook"; then
        backup="$installed_hook.before-aftercart"
        if [[ -e "$backup" ]]; then
            echo "Existing hook differs and backup already exists: $installed_hook" >&2
            exit 1
        fi
        cp "$installed_hook" "$backup"
        echo "Backed up existing $hook hook to $backup"
    fi
    cp "$source_hook" "$installed_hook"
    chmod +x "$installed_hook"
done

echo "Installed Aftercart hooks in $hooks_dir"

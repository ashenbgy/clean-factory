#!/usr/bin/env bash
# clean-factory: clean project caches, user caches and temp files on Ubuntu. Always asks first.
# Usage: ./clean.sh [--cli] [projects-folder]
#   Opens windows (zenity) when a desktop is available; --cli forces terminal prompts.
set -euo pipefail

gui=0
if [[ "${1:-}" == --cli ]]; then shift
elif [[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]] && command -v zenity >/dev/null; then gui=1; fi
T="Clean Factory"; nl=$'\n'
tmpf=$(mktemp); trap 'rm -f "$tmpf"' EXIT

say() { if ((gui)); then zenity --info --title "$T" --width 400 --text "$1" 2>/dev/null; else echo "$1"; fi; }
ask() { if ((gui)); then zenity --question --title "$T" --width 450 --text "$1" 2>/dev/null
        else local a; read -rp "$1 [y/N] " a; [[ "$a" =~ ^[yY]$ ]]; fi; }
# Run a slow command, output to $tmpf, with a spinner window in GUI mode.
busy() { local msg=$1; shift
         if ((gui)); then { "$@" > "$tmpf"; } | zenity --progress --pulsate --auto-close --no-cancel --title "$T" --text "$msg" 2>/dev/null
         else echo "$msg"; "$@" > "$tmpf"; fi; }
sizes() { for p in "$@"; do printf '%s\t%s\n' "$(du -sh -- "$p" 2>/dev/null | cut -f1)" "$p"; done; }

# Show items with sizes, let the user pick, confirm, delete.
review() {
  local title="$1"; shift
  local items=("$@") chosen=() p
  if ((${#items[@]} == 0)); then say "$title: nothing found."; return; fi
  busy "Measuring $title..." sizes "${items[@]}"

  if ((gui)); then
    local rows=() s
    while IFS=$'\t' read -r s p; do rows+=(TRUE "$s" "$p"); done < "$tmpf"
    mapfile -t chosen < <(zenity --list --checklist --title "$T — $title" --width 900 --height 600 \
      --text "Untick anything you want to keep:" --column Delete --column Size --column Path \
      --print-column 3 --separator $'\n' "${rows[@]}" 2>/dev/null) || return 0
  else
    echo; echo "== $title =="; cat "$tmpf"
    local mode ans
    read -rp "Delete [a]ll, ask for [e]ach, or [n]othing? " mode
    case "$mode" in
      a|A) chosen=("${items[@]}") ;;
      e|E) while IFS=$'\t' read -r -u 3 s p; do
             read -rp "Delete $s  $p ? [y/N/q] " ans || ans=q
             case "$ans" in y|Y) chosen+=("$p") ;; q|Q) break ;; esac
           done 3< "$tmpf" ;;
    esac
  fi
  ((${#chosen[@]})) || { say "Nothing deleted."; return; }
  ((gui)) && ! ask "Permanently delete ${#chosen[@]} item(s)?" && { say "Nothing deleted."; return; }
  rm -rf -- "${chosen[@]}" 2>/dev/null || true
  say "Deleted ${#chosen[@]} item(s)."
}

# ---- Pick the projects folder ----
root="${1:-}"
if [[ -z "$root" ]]; then
  if ((gui)); then root=$(zenity --file-selection --directory --title "$T — choose your projects folder" 2>/dev/null) || exit 0
  else root=.; fi
fi
[[ -d "$root" ]] || { say "Not a folder: $root"; exit 1; }

# ---- 1. Project caches ----
dirs=(node_modules __pycache__ .pytest_cache .mypy_cache .ruff_cache .tox .venv venv
      .next .nuxt .svelte-kit .angular .parcel-cache .turbo .gradle .sass-cache
      target build dist out coverage .nyc_output)
files=('*.pyc' '*.pyo' '.DS_Store' 'Thumbs.db' '*.log' '*~' '*.swp' '*.tmp')
name_expr() { local first=1; for n in "$@"; do ((first)) || printf '%s\0' -o; printf '%s\0' -name "$n"; first=0; done; }
mapfile -d '' dexpr < <(name_expr "${dirs[@]}")
mapfile -d '' fexpr < <(name_expr "${files[@]}")
# Skip .git; prune matched dirs so we don't list junk inside junk.
busy "Scanning $root..." find "$root" -name .git -prune -o \
  \( -type d \( "${dexpr[@]}" \) -prune -print0 \) -o \( -type f \( "${fexpr[@]}" \) -print0 \)
mapfile -d '' project < "$tmpf"
review "Project caches" "${project[@]}"

# ---- 2. User caches (re-created automatically when needed) ----
user=()
for p in "$HOME"/.cache/* "$HOME"/.npm/_cacache "$HOME"/.gradle/caches \
         "$HOME"/.cargo/registry/cache "$HOME"/.m2/repository \
         "$HOME"/.local/share/Trash/files "$HOME"/.local/share/Trash/info; do
  [[ -e "$p" ]] && user+=("$p")
done
review "User caches and Trash" "${user[@]}"

# ---- 3. Temp files: yours, in /tmp and /var/tmp, untouched for 2+ days ----
mapfile -d '' tmp < <(find /tmp /var/tmp -mindepth 1 -maxdepth 1 -user "$USER" -mtime +1 ! -path "$tmpf" -print0 2>/dev/null)
review "Old temp files" "${tmp[@]}"

# ---- 4. System caches (admin password) ----
root_cmd() { if ((gui)); then pkexec "$@"; else sudo "$@"; fi; }
if command -v apt-get >/dev/null && ask "Clear APT package cache ($(du -sh /var/cache/apt/archives 2>/dev/null | cut -f1))?${nl}Needs admin password."; then
  root_cmd apt-get clean && say "APT cache cleared."
fi
if command -v journalctl >/dev/null && ask "$(journalctl --disk-usage 2>/dev/null)${nl}${nl}Shrink system logs to 100M? Needs admin password."; then
  root_cmd journalctl --vacuum-size=100M >/dev/null && say "System logs shrunk."
fi
say "All done."

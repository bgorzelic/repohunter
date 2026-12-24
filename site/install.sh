#!/bin/sh
# RepoHunter installer.
#
#   curl -fsSL https://repohunter.dev/install.sh | sh
#   curl -fsSL https://raw.githubusercontent.com/bgorzelic/repohunter/main/site/install.sh | sh
#
# What it does, in order:
#   1. Looks at what you already have: uv, pipx or pip, and which AI agents are installed.
#   2. Installs RepoHunter with the installer you pick. With nothing to pick from, it installs
#      uv (https://docs.astral.sh/uv/) with uv's own installer and uses that.
#   3. Connects RepoHunter to an agent only if you say yes, or pass --connect.
#   4. Runs `repohunter doctor` and prints the first things to try.
#   5. Offers to run it once: on the checkout you are standing in, which is read on this machine
#      and uploads nothing, or on a public repo you name.
#
# It needs no sudo. Run from a terminal it asks before each choice; piped with no terminal, or
# with --yes, it takes the first installer found and connects nothing.
#
# Options (after `| sh -s --`), or the matching environment variable:
#   --method uv|pipx|pip    REPOHUNTER_METHOD     which installer to use
#   --version X.Y.Z         REPOHUNTER_VERSION    one release instead of the latest
#   --connect LIST          REPOHUNTER_CONNECT    agents to connect: claude,codex,gemini or all
#   --try REPO              REPOHUNTER_TRY        run once after installing: owner/repo, or . for
#                                                 the checkout you are in
#   --yes                   REPOHUNTER_YES=1      ask nothing
#   --dry-run                                     print the commands, run none
set -eu

METHOD="${REPOHUNTER_METHOD:-}"
VERSION="${REPOHUNTER_VERSION:-}"
CONNECT="${REPOHUNTER_CONNECT:-}"
TRY="${REPOHUNTER_TRY:-}"
YES="${REPOHUNTER_YES:-}"
DRY=""

say() { printf '%s\n' "$*"; }
fail() { printf 'repohunter install: %s\n' "$*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }
run() {
  say "  \$ $*"
  if [ -z "$DRY" ]; then "$@"; fi
}

# The script arrives on stdin when piped, so questions are read from the terminal itself.
can_ask() {
  [ -z "$YES" ] && [ -z "$DRY" ] && [ -r /dev/tty ] && [ -w /dev/tty ] && (: </dev/tty) 2>/dev/null
}
ask() {
  printf '%s ' "$1" >/dev/tty
  answer=""
  read -r answer </dev/tty || answer=""
  printf '%s' "$answer"
}

usage() {
  say "RepoHunter installer.  curl -fsSL https://repohunter.dev/install.sh | sh -s -- [options]"
  say "  --method uv|pipx|pip   which installer to use (default: the first one found)"
  say "  --version X.Y.Z        one release instead of the latest"
  say "  --connect LIST         agents to connect: claude,codex,gemini or all"
  say "  --try REPO             run once after installing: owner/repo, or . for this checkout"
  say "  --yes                  ask nothing"
  say "  --dry-run              print the commands, run none"
}

parse_args() {
  while [ $# -gt 0 ]; do
    case "$1" in
      --method) [ $# -ge 2 ] || fail "--method needs uv, pipx or pip"; METHOD="$2"; shift 2 ;;
      --method=*) METHOD="${1#*=}"; shift ;;
      --version) [ $# -ge 2 ] || fail "--version needs a release such as 0.13.1"; VERSION="$2"; shift 2 ;;
      --version=*) VERSION="${1#*=}"; shift ;;
      --connect) [ $# -ge 2 ] || fail "--connect needs claude, codex, gemini or all"; CONNECT="$2"; shift 2 ;;
      --connect=*) CONNECT="${1#*=}"; shift ;;
      --try) [ $# -ge 2 ] || fail "--try needs owner/repo, or . for this checkout"; TRY="$2"; shift 2 ;;
      --try=*) TRY="${1#*=}"; shift ;;
      --yes|-y) YES=1; shift ;;
      --dry-run) DRY=1; shift ;;
      --help|-h) usage; exit 0 ;;
      *) fail "unknown option: $1 (try --help)" ;;
    esac
  done
  case "$METHOD" in ""|uv|pipx|pip) ;; *) fail "--method must be uv, pipx or pip, not '$METHOD'" ;; esac
  case "$VERSION" in ""|[0-9]*.[0-9]*) ;; *) fail "--version must look like 0.13.1, not '$VERSION'" ;; esac
}

python_cmd() {
  if have python3; then printf 'python3'; elif have python; then printf 'python'; fi
}
have_pip() {
  py="$(python_cmd)"
  [ -n "$py" ] && "$py" -m pip --version >/dev/null 2>&1
}

found_methods() {
  found=""
  if have uv; then found="$found uv"; fi
  if have pipx; then found="$found pipx"; fi
  if have_pip; then found="$found pip"; fi
  printf '%s' "${found# }"
}

choose_method() {
  found="$(found_methods)"
  if [ -n "$METHOD" ]; then
    case " $found " in
      *" $METHOD "*) return ;;
    esac
    [ "$METHOD" = "uv" ] && return   # uv is the one this script can install for you
    fail "--method $METHOD was asked for, but $METHOD is not installed."
  fi
  if [ -z "$found" ]; then
    METHOD="uv"
    return
  fi
  set -- $found
  METHOD="$1"
  if [ $# -gt 1 ] && can_ask; then
    say "Installers found: $found"
    picked="$(ask "Install with which one? [$METHOD]")"
    if [ -n "$picked" ]; then
      case " $found " in
        *" $picked "*) METHOD="$picked" ;;
        *) fail "'$picked' is not one of: $found" ;;
      esac
    fi
  fi
}

install_uv() {
  have curl || fail "curl is needed to install uv. Install uv yourself (https://docs.astral.sh/uv/) and run this again."
  say "No installer found. Installing uv from astral.sh ..."
  if [ -n "$DRY" ]; then
    say "  \$ curl -LsSf https://astral.sh/uv/install.sh | sh"
    return
  fi
  curl -LsSf https://astral.sh/uv/install.sh | sh
  # uv's installer puts the binary in one of these; this shell has not re-read its PATH yet.
  PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
  export PATH
  have uv || fail "uv was installed but is not on PATH. Open a new terminal and run this again."
}

install_repohunter() {
  package="repohunter"
  if [ -n "$VERSION" ]; then package="repohunter==$VERSION"; fi
  say "Installing $package with $METHOD ..."
  case "$METHOD" in
    uv)
      have uv || install_uv
      run uv tool install --upgrade "$package"
      BIN="$(uv tool dir --bin 2>/dev/null || true)"
      PATH_HINT="uv tool update-shell"
      ;;
    pipx)
      run pipx install --force "$package"
      BIN="$(pipx environment --value PIPX_BIN_DIR 2>/dev/null || true)"
      PATH_HINT="pipx ensurepath"
      ;;
    pip)
      py="$(python_cmd)"
      run "$py" -m pip install --user --upgrade "$package" || fail "pip refused. On systems that manage Python for you, use uv instead:  --method uv"
      BIN="$("$py" -c 'import os, site; print(os.path.join(site.getuserbase(), "bin"))' 2>/dev/null || true)"
      PATH_HINT="add $BIN to your PATH"
      ;;
  esac
}

found_agents() {
  agents=""
  if have claude; then agents="$agents claude"; fi
  if have codex; then agents="$agents codex"; fi
  if have gemini; then agents="$agents gemini"; fi
  if have cursor || [ -d "$HOME/.cursor" ]; then agents="$agents cursor"; fi
  if have code; then agents="$agents vscode"; fi
  printf '%s' "${agents# }"
}

agent_name() {
  case "$1" in
    claude) printf 'Claude Code' ;; codex) printf 'Codex' ;; gemini) printf 'Gemini CLI' ;;
    cursor) printf 'Cursor' ;; vscode) printf 'VS Code' ;;
  esac
}

# What connects each agent. Cursor and VS Code are connected from the install page, not a command.
agent_command() {
  case "$1" in
    claude) printf 'claude mcp add repohunter -- %s' "$MCP" ;;
    codex) printf 'codex mcp add repohunter -- %s' "$MCP" ;;
    gemini) printf 'gemini extensions install https://github.com/bgorzelic/repohunter' ;;
  esac
}

connect_agents() {
  AGENTS="$(found_agents)"
  LEFT=""
  for agent in $AGENTS; do
    command_line="$(agent_command "$agent")"
    if [ -z "$command_line" ]; then
      LEFT="$LEFT $agent"
      continue
    fi
    wanted=""
    case ",$CONNECT," in
      *",all,"*|*",$agent,"*) wanted=1 ;;
    esac
    if [ -z "$wanted" ] && [ -z "$CONNECT" ] && can_ask; then
      reply="$(ask "Connect RepoHunter to $(agent_name "$agent")? [y/N]")"
      case "$reply" in y|Y|yes|Yes) wanted=1 ;; esac
    fi
    if [ -n "$wanted" ]; then
      say "Connecting $(agent_name "$agent") ..."
      # shellcheck disable=SC2086  # the command line is split into words on purpose
      if run $command_line; then DONE="$DONE $agent"; else LEFT="$LEFT $agent"; fi
    else
      LEFT="$LEFT $agent"
    fi
  done
}

first_run() {
  say ""
  if [ -z "$DRY" ] && [ -x "$RH" ]; then
    "$RH" doctor || true
    say ""
  fi
  say "RepoHunter is installed. First things to try:"
  say "  repohunter fastapi/fastapi           is this repo worth adopting? GO, MAYBE or SKIP"
  say "  repohunter scan <owner/repo>         safety scan before an agent reads it"
  say "  repohunter guard pip install <name>  check a package name before it installs"
  say "  repohunter explore                   3-D map of the repo you are in"
  say "  repohunter help                      every command"
  say ""
  for agent in $DONE; do
    say "$(agent_name "$agent"): connected. Ask it to check a repo before it builds or installs."
  done
  for agent in $LEFT; do
    command_line="$(agent_command "$agent")"
    if [ -n "$command_line" ]; then
      say "$(agent_name "$agent"): found. To connect it:  $command_line"
    else
      say "$(agent_name "$agent"): found. One click to connect:  https://repohunter.dev/install"
    fi
  done
  if [ -z "$AGENTS" ]; then
    say "No AI agent found on this machine. To connect one later:  https://repohunter.dev/install"
  fi
  if ! have repohunter; then
    say ""
    say "repohunter is not on your PATH yet. Run:  $PATH_HINT   then open a new terminal."
    say "Until then it is at: $RH"
  fi
}

# owner/repo, with only the characters GitHub allows in either part.
is_slug() {
  case "$1" in
    */*/*|/*|*/|-*) return 1 ;;
    */*) ;;
    *) return 1 ;;
  esac
  case "$1" in
    *[!A-Za-z0-9._/-]*) return 1 ;;
  esac
  return 0
}

try_it() {
  target="$TRY"
  if [ -z "$target" ] && can_ask; then
    say ""
    if git rev-parse --show-toplevel >/dev/null 2>&1; then
      reply="$(ask "Scan the checkout you are in now? It is read here and nothing is uploaded. [Y/n]")"
      case "$reply" in ""|y|Y|yes|Yes) target="." ;; esac
    fi
    if [ -z "$target" ]; then
      target="$(ask "Check a public repo now? Type owner/repo, or press Enter to skip:")"
    fi
  fi
  [ -n "$target" ] || return 0
  say ""
  if [ "$target" = "." ]; then
    top="$(git rev-parse --show-toplevel 2>/dev/null)" || { say "Not inside a Git checkout, so there is nothing local to scan."; return 0; }
    run "$RH" scan --repo "$top" || true
  elif is_slug "$target"; then
    run "$RH" "$target" || true
  else
    say "'$target' is not owner/repo. Skipped. Later:  repohunter <owner/repo>"
  fi
}

main() {
  BIN=""; PATH_HINT=""; AGENTS=""; DONE=""; LEFT=""
  parse_args "$@"
  choose_method
  install_repohunter
  if [ -n "$BIN" ] && [ -x "$BIN/repohunter" ]; then
    RH="$BIN/repohunter"; MCP="$BIN/repohunter-mcp"
  else
    RH="$(command -v repohunter 2>/dev/null || printf 'repohunter')"; MCP="repohunter-mcp"
  fi
  # A full path keeps the agent working even when its own PATH lacks the install directory.
  if have repohunter-mcp; then MCP="repohunter-mcp"; fi
  connect_agents
  first_run
  try_it
}

# Everything runs from main so a download that stops halfway runs nothing.
main "$@"

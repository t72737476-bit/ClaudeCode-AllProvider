#!/usr/bin/env bash
# Install the latest Claude Termux release artifact and the PocketClaude
# proxy server into Termux.
set -Eeuo pipefail

REPO="${CLAUDE_TERMUX_REPO:-wallentx/claude-code-termux}"
ASSET="${CLAUDE_TERMUX_ASSET:-claude-termux-aarch64.tar.gz}"
BASE_URL="${CLAUDE_TERMUX_BASE_URL:-https://github.com/$REPO/releases/latest/download}"
URL="${CLAUDE_TERMUX_URL:-$BASE_URL/$ASSET}"
CHECKSUM_URL="${CLAUDE_TERMUX_CHECKSUM_URL:-$URL.sha256}"
PC_REPO="${POCKETCLAUDE_REPO:-t72737476-bit/ClaudeCode-AllProvider}"
PC_BRANCH="${POCKETCLAUDE_BRANCH:-dev}"
PC_HOME="${POCKETCLAUDE_HOME:-$HOME/.claude-proxy}"
PC_SKIP_SERVER="${POCKETCLAUDE_SKIP_SERVER:-0}"
DRY_RUN=0

if [[ -t 1 ]]; then
  BOLD="\033[1m"
  GREEN="\033[32m"
  RED="\033[31m"
  CYAN="\033[36m"
  YELLOW="\033[33m"
  DIM="\033[2m"
  RESET="\033[0m"
else
  BOLD="" GREEN="" RED="" CYAN="" YELLOW="" DIM="" RESET=""
fi

info() { printf '%b\n' " ${CYAN}[..]${RESET} ${DIM}$*${RESET}"; }
ok() { printf '%b\n' " ${GREEN}[OK]${RESET} $*"; }
warn() { printf '%b\n' " ${YELLOW}[WARN]${RESET} $*" >&2; }
die() { printf '%b\n' " ${RED}[ERR]${RESET} $*" >&2; exit 1; }

show_help() {
  cat <<'EOF'
Usage: ./install.sh

Downloads the latest Claude Termux release artifact from GitHub and installs:
  $PREFIX/bin/claude         PocketClaude launcher (wrapper)
  $PREFIX/bin/claude-core    official Termux launcher (C binary)
  $PREFIX/bin/claude.glibc   official Claude payload
  $PREFIX/bin/claude-termux-update
  $HOME/.claude-proxy/server PocketClaude proxy server + Admin UI

Options:
  --dry-run                     Check local prerequisites without downloading
  --no-server                   Skip PocketClaude server installation

Environment:
  CLAUDE_TERMUX_REPO          GitHub repo for the Claude payload, default wallentx/claude-code-termux
  CLAUDE_TERMUX_URL           Override release tarball URL
  CLAUDE_TERMUX_CHECKSUM_URL  Override tarball sha256 URL
  CLAUDE_TERMUX_SKIP_VERIFY=1 Skip installed `claude-core --version` verification
  CLAUDE_TERMUX_NO_AETHER=1   Use the traditional glibc loader even on Aether
  POCKETCLAUDE_REPO           GitHub repo for the proxy server, default t72737476-bit/ClaudeCode-AllProvider
  POCKETCLAUDE_BRANCH         Branch/tag for the proxy server, default dev
  POCKETCLAUDE_SKIP_SERVER=1  Same as --no-server
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run)
      DRY_RUN=1
      ;;
    --no-server)
      PC_SKIP_SERVER=1
      ;;
    -h|--help)
      show_help
      exit 0
      ;;
    *)
      die "Unknown argument: $1"
      ;;
  esac
  shift
done

if [[ -z "${TERMUX_VERSION:-}" || -z "${PREFIX:-}" ]]; then
  die "This installer is only for native Termux."
fi

[[ "$(uname -m)" == "aarch64" ]] || die "Architecture must be aarch64."
command -v curl >/dev/null 2>&1 || die "curl is required."
command -v tar >/dev/null 2>&1 || die "tar is required."
command -v install >/dev/null 2>&1 || die "install is required."

GLIBC_LOADER="${PREFIX}/glibc/lib/ld-linux-aarch64.so.1"
CA_BUNDLE="${PREFIX}/etc/tls/cert.pem"
if [[ "${CLAUDE_TERMUX_NO_AETHER:-0}" =~ ^(1|true|yes|on)$ || ! -x "$PREFIX/bin/aether-run" ]]; then
  [[ -x "$GLIBC_LOADER" ]] || die "Missing Termux glibc loader: $GLIBC_LOADER. Install glibc-repo and glibc."
fi
[[ -r "$CA_BUNDLE" ]] || die "Missing Termux CA bundle: $CA_BUNDLE. Install ca-certificates."
if [[ ! -r "${PREFIX}/etc/resolv.conf" ]]; then
  info "Resolver config missing: ${PREFIX}/etc/resolv.conf. The launcher will use its local DNS proxy fallback."
fi
if [[ "$DRY_RUN" -eq 1 ]]; then
  ok "Installer dry run passed"
  info "Release URL: $URL"
  exit 0
fi

TMP_ROOT="${TMPDIR:-$PREFIX/tmp}"
ARCHIVE="${TMP_ROOT%/}/$ASSET"
CHECKSUM_FILE="${ARCHIVE}.sha256"
EXTRACT_DIR="${TMP_ROOT%/}/.claude-termux-install.$$"
PC_ARCHIVE="${TMP_ROOT%/}/pocketclaude-repo.tgz"
INSTALL_BIN_DIR="${PREFIX}/bin"
CLAUDE_BAK=""
CLAUDE_CORE_BAK=""
PAYLOAD_BAK=""
UPDATER_BAK=""
INSTALL_SUCCESS=0

cleanup() {
  rm -rf "$EXTRACT_DIR"
  if [[ "$INSTALL_SUCCESS" -eq 1 ]]; then
    [[ -n "$CLAUDE_BAK" && -f "$CLAUDE_BAK" ]] && rm -f "$CLAUDE_BAK"
    [[ -n "$CLAUDE_CORE_BAK" && -f "$CLAUDE_CORE_BAK" ]] && rm -f "$CLAUDE_CORE_BAK"
    [[ -n "$PAYLOAD_BAK" && -f "$PAYLOAD_BAK" ]] && rm -f "$PAYLOAD_BAK"
    [[ -n "$UPDATER_BAK" && -f "$UPDATER_BAK" ]] && rm -f "$UPDATER_BAK"
    return 0
  fi

  [[ -f "$INSTALL_BIN_DIR/claude" ]] && rm -f "$INSTALL_BIN_DIR/claude"
  [[ -f "$INSTALL_BIN_DIR/claude-core" ]] && rm -f "$INSTALL_BIN_DIR/claude-core"
  [[ -f "$INSTALL_BIN_DIR/claude.glibc" ]] && rm -f "$INSTALL_BIN_DIR/claude.glibc"
  [[ -f "$INSTALL_BIN_DIR/claude-termux-update" ]] && rm -f "$INSTALL_BIN_DIR/claude-termux-update"
  [[ -n "$CLAUDE_BAK" && -f "$CLAUDE_BAK" ]] && mv -f "$CLAUDE_BAK" "$INSTALL_BIN_DIR/claude"
  [[ -n "$CLAUDE_CORE_BAK" && -f "$CLAUDE_CORE_BAK" ]] && mv -f "$CLAUDE_CORE_BAK" "$INSTALL_BIN_DIR/claude-core"
  [[ -n "$PAYLOAD_BAK" && -f "$PAYLOAD_BAK" ]] && mv -f "$PAYLOAD_BAK" "$INSTALL_BIN_DIR/claude.glibc"
  [[ -n "$UPDATER_BAK" && -f "$UPDATER_BAK" ]] && mv -f "$UPDATER_BAK" "$INSTALL_BIN_DIR/claude-termux-update"
}
trap cleanup EXIT

mkdir -p "$TMP_ROOT" "$EXTRACT_DIR" "$INSTALL_BIN_DIR"

info "Downloading $URL"
curl -fL --retry 3 --retry-delay 2 -o "$ARCHIVE" "$URL"

if command -v sha256sum >/dev/null 2>&1; then
  info "Downloading checksum"
  if curl -fL --retry 3 --retry-delay 2 -o "$CHECKSUM_FILE" "$CHECKSUM_URL"; then
    (cd "$(dirname "$ARCHIVE")" && sha256sum -c "$(basename "$CHECKSUM_FILE")")
    ok "Checksum verified"
  else
    info "Checksum unavailable; continuing without checksum verification"
  fi
fi

info "Extracting release artifact"
tar -xzf "$ARCHIVE" -C "$EXTRACT_DIR" claude claude.glibc claude-termux-update
[[ -x "$EXTRACT_DIR/claude" ]] || die "Artifact missing executable: claude"
[[ -s "$EXTRACT_DIR/claude.glibc" ]] || die "Artifact missing payload: claude.glibc"
[[ -x "$EXTRACT_DIR/claude-termux-update" ]] ||
  die "Artifact missing updater: claude-termux-update"

if [[ -f "$INSTALL_BIN_DIR/claude" ]]; then
  CLAUDE_BAK="$INSTALL_BIN_DIR/claude.bak.$$"
  mv -f "$INSTALL_BIN_DIR/claude" "$CLAUDE_BAK"
fi
if [[ -f "$INSTALL_BIN_DIR/claude-core" ]]; then
  CLAUDE_CORE_BAK="$INSTALL_BIN_DIR/claude-core.bak.$$"
  mv -f "$INSTALL_BIN_DIR/claude-core" "$CLAUDE_CORE_BAK"
fi
if [[ -f "$INSTALL_BIN_DIR/claude.glibc" ]]; then
  PAYLOAD_BAK="$INSTALL_BIN_DIR/claude.glibc.bak.$$"
  mv -f "$INSTALL_BIN_DIR/claude.glibc" "$PAYLOAD_BAK"
fi
if [[ -f "$INSTALL_BIN_DIR/claude-termux-update" ]]; then
  UPDATER_BAK="$INSTALL_BIN_DIR/claude-termux-update.bak.$$"
  mv -f "$INSTALL_BIN_DIR/claude-termux-update" "$UPDATER_BAK"
fi

install -m 0755 "$EXTRACT_DIR/claude" "$INSTALL_BIN_DIR/claude-core"
install -m 0755 "$EXTRACT_DIR/claude.glibc" "$INSTALL_BIN_DIR/claude.glibc"
install -m 0755 "$EXTRACT_DIR/claude-termux-update" "$INSTALL_BIN_DIR/claude-termux-update"
ok "Installed Claude Termux payload to $INSTALL_BIN_DIR"

install_pocketclaude_server() {
  info "Downloading PocketClaude server ($PC_REPO@$PC_BRANCH)"
  curl -fL --retry 3 --retry-delay 2 -o "$PC_ARCHIVE" \
    "https://codeload.github.com/$PC_REPO/tar.gz/$PC_BRANCH" || {
    warn "Could not download PocketClaude server; Claude Code will still work without it."
    return 1
  }
  local root
  root="$(tar -tzf "$PC_ARCHIVE" | head -1 | cut -d/ -f1)"
  mkdir -p "$PC_HOME"
  rm -rf "${PC_HOME:?}/server" "${PC_HOME:?}/bin"
  tar -xzf "$PC_ARCHIVE" -C "$PC_HOME" --strip-components=1 "$root/server" "$root/bin"
  rm -f "$PC_ARCHIVE"

  info "Installing PocketClaude launcher wrapper"
  install -m 0755 "$PC_HOME/bin/claude" "$INSTALL_BIN_DIR/claude"

  if ! command -v python >/dev/null 2>&1; then
    warn "python is missing; run: pkg install python -y, then re-run this installer."
    return 1
  fi
  info "Creating Python environment at $PC_HOME/venv"
  if ! python -m venv "$PC_HOME/venv"; then
    warn "venv bootstrap failed; retrying without bundled pip"
    rm -rf "${PC_HOME:?}/venv"
    python -m venv --without-pip --system-site-packages "$PC_HOME/venv" \
      || { warn "Could not create venv."; return 1; }
  fi
  if [ -x "$PC_HOME/venv/bin/pip" ]; then
    "$PC_HOME/venv/bin/pip" install --quiet -r "$PC_HOME/server/requirements.txt" || {
      warn "Could not install server dependencies."
      warn "Try: pkg install rust binutils -y, then re-run this installer."
      return 1
    }
  else
    python -m pip install --quiet -r "$PC_HOME/server/requirements.txt" || {
      warn "Could not install server dependencies."
      warn "Try: pkg install rust binutils -y, then re-run this installer."
      return 1
    }
  fi
  ok "PocketClaude server installed at $PC_HOME/server"
}

if [[ "$PC_SKIP_SERVER" != "1" ]]; then
  install_pocketclaude_server || true
else
  info "Skipping PocketClaude server (--no-server)"
fi

if [[ "${CLAUDE_TERMUX_SKIP_VERIFY:-0}" != "1" ]]; then
  info "Running installed smoke test: claude-core --version"
  VERSION="$("$INSTALL_BIN_DIR/claude-core" --version)"
  ok "Claude online: $VERSION"
fi

INSTALL_SUCCESS=1
cleanup
trap - EXIT

printf '\n%b\n' "${GREEN}${BOLD}Installation complete.${RESET}"
info "Run: ${BOLD}claude${RESET}"
if [[ "$PC_SKIP_SERVER" != "1" && -f "$PC_HOME/server/pocketclaude/main.py" ]]; then
  info "Admin UI: ${BOLD}http://127.0.0.1:8082/admin${RESET} (after first 'claude' start)"
fi

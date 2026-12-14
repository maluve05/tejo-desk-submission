#!/usr/bin/env bash
set -euo pipefail

CLOUD_MODE=0
for arg in "$@"; do
  case "$arg" in
    --cloud) CLOUD_MODE=1 ;;
    *)
      echo "Usage: $0 [--cloud]" >&2
      exit 1
      ;;
  esac
done

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_DIR="$REPO_DIR/.venv"
VENV_PY="$VENV_DIR/bin/python"

if [ ! -x "$VENV_PY" ]; then
  if command -v uv >/dev/null 2>&1; then
    uv venv --seed --no-python-downloads "$VENV_DIR"
  else
    python3 -m venv "$VENV_DIR"
  fi
fi

if command -v uv >/dev/null 2>&1; then
  uv pip install --python "$VENV_PY" -r "$REPO_DIR/requirements.txt" 'mcp>=2.3' 'boto3'
else
  "$VENV_DIR/bin/pip" install --no-input -r "$REPO_DIR/requirements.txt" 'mcp>=2.3' 'boto3'
fi

if [ "$CLOUD_MODE" -eq 1 ]; then
  touch "$HOME/.bashrc"
  sed -i '/case \$- in/,/esac/d' "$HOME/.bashrc" 2>/dev/null || true
  VENV_LINE="export PATH=\"${VENV_DIR}/bin:\$PATH\""
  grep -qxF "$VENV_LINE" "$HOME/.bashrc" || echo "$VENV_LINE" >> "$HOME/.bashrc"
fi

if command -v npm >/dev/null 2>&1 && ! command -v wrangler >/dev/null 2>&1; then
  npm install -g --no-fund --no-audit wrangler
fi

if ! command -v gitleaks >/dev/null 2>&1; then
  if [ "$(uname -s)" = "Darwin" ] && command -v brew >/dev/null 2>&1; then
    brew install gitleaks
  elif command -v apt-get >/dev/null 2>&1; then
    if [ "$(id -u)" -eq 0 ]; then
      DEBIAN_FRONTEND=noninteractive apt-get update -qq
      DEBIAN_FRONTEND=noninteractive apt-get install -y -qq gitleaks
    elif command -v sudo >/dev/null 2>&1 && { [ "$CLOUD_MODE" -eq 1 ] || sudo -n true 2>/dev/null; }; then
      sudo DEBIAN_FRONTEND=noninteractive apt-get update -qq
      sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq gitleaks
    else
      echo "Note: gitleaks not installed; install manually via your package manager." >&2
    fi
  else
    echo "Note: gitleaks not installed; install manually via Homebrew, apt, or GitHub releases." >&2
  fi
fi

if [ "$CLOUD_MODE" -eq 0 ]; then
  echo ""
  echo "Environment ready in $REPO_DIR"
  echo "Activate with: source \"$VENV_DIR/bin/activate\""
  echo "Run tests with: python3 \"$REPO_DIR/run_tests.py\" && pytest"
fi

#!/usr/bin/env bash
# The system Python on Ubuntu 24.04 cannot run the MA client. Keep the
# interpreter outside staging and move the isolated environment with the app.
set -euo pipefail
app_root="${1:?missing app directory}"
bootstrap=$(mktemp -d)
trap 'rm -rf "$bootstrap"' EXIT
pip3 install -q --target "$bootstrap" --no-deps uv==0.13.13
uv="$bootstrap/bin/uv"
export UV_PYTHON_INSTALL_DIR=/opt/sendspin-python
export UV_LINK_MODE=copy
"$uv" venv --python 3.13 --relocatable --clear "$app_root/.venv"
"$uv" pip install --python "$app_root/.venv/bin/python" --no-deps -r "$app_root/requirements.txt" "$app_root"
cat > "$app_root/sendspin-client" <<'EOF'
#!/bin/sh
exec "$(dirname "$0")/.venv/bin/python" -m sendspin_bridge "$@"
EOF
chmod +x "$app_root/sendspin-client"

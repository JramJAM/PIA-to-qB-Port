#!/usr/bin/env bash
set -euo pipefail
sudo apt-get update
sudo apt-get install -y --no-install-recommends bandit shellcheck python3-gi gir1.2-gtk-4.0 librsvg2-common weston
curl -fsSL --retry 3 https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_linux_amd64.tar.gz -o "$RUNNER_TEMP/lint.tar.gz"
echo "8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8  $RUNNER_TEMP/lint.tar.gz" | sha256sum -c -
tar -xzf "$RUNNER_TEMP/lint.tar.gz" -C "$RUNNER_TEMP" actionlint
"$RUNNER_TEMP/actionlint"
shellcheck 'src/PIA to qB Port' src/app/Settings scripts/*.sh tests/*.sh
bash tests/test_publish.sh
python3 -m compileall -q src scripts tests
bandit -q -r -lll scripts src
if git grep -IlE 'BEGIN ([A-Z0-9]+ )?PRIVATE KEY-----|gh[pousr]_[a-zA-Z0-9]{36}|github_pat_[a-zA-Z0-9_]{82}|AKIA[A-Z0-9]{16}' -- .; then
    echo "Possible secret in tracked files" >&2
    exit 1
fi
export XDG_RUNTIME_DIR
XDG_RUNTIME_DIR=$(mktemp -d)
export WAYLAND_DISPLAY=wayland-ci GDK_BACKEND=wayland
weston --backend=headless-backend.so --socket="$WAYLAND_DISPLAY" --idle-time=0 &
pid=$!
trap 'kill "$pid" || true' EXIT
for _ in {1..100}; do
    if [[ -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" ]]; then break; fi
    sleep 0.1
done
/usr/bin/python3 -I -B tests/test_palettes.py -v
/usr/bin/python3 -I -B tests/test_settings_gtk.py -v

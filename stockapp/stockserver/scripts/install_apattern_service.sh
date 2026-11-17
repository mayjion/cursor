#!/usr/bin/env bash
# 安装开机自启：Linux 用 systemd 用户服务，macOS 用 launchd。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OS="$(uname -s)"

if [[ "$OS" == "Linux" ]]; then
  mkdir -p "$HOME/.config/systemd/user"
  sed "s|__APP_ROOT__|${ROOT}|g" "$ROOT/deploy/apattern.service" > "$HOME/.config/systemd/user/apattern.service"
  systemctl --user daemon-reload
  systemctl --user enable --now apattern.service
  echo "已安装。日志：journalctl --user -u apattern -f"
  echo "面板：http://127.0.0.1:8790/"
  echo "若希望没登录也运行：sudo loginctl enable-linger \"$USER\""
elif [[ "$OS" == "Darwin" ]]; then
  mkdir -p "$HOME/Library/LaunchAgents"
  sed "s|__APP_ROOT__|${ROOT}|g" "$ROOT/deploy/com.stockserver.apattern.plist" > "$HOME/Library/LaunchAgents/com.stockserver.apattern.plist"
  launchctl bootout "gui/$(id -u)/com.stockserver.apattern" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/com.stockserver.apattern.plist"
  echo "已安装。面板：http://127.0.0.1:8790/"
else
  echo "当前是 ${OS}。请直接运行 ./scripts/run_apattern.sh"
  exit 1
fi

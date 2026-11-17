#!/bin/bash
# 在访达里双击即可。macOS 会用终端打开。
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR/.."
(sleep 2 && open "http://127.0.0.1:8790/") >/dev/null 2>&1 &
"$DIR/run_apattern.sh" serve
status=$?
echo
echo "服务已退出（码 ${status}）。按回车关闭窗口。"
read -r _
exit "$status"

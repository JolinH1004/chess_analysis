#!/usr/bin/env bash
# 在 repo 根目錄執行：sudo bash web/install_web.sh   （需要 frontend/ 資料夾）
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP=/opt/web
[ -f "$ROOT/frontend/index.html" ] || { echo "找不到 frontend/index.html"; exit 1; }
if command -v dnf >/dev/null; then dnf install -y python3.12 python3.12-pip; PYBIN=python3.12
else apt-get update && apt-get install -y python3 python3-venv python3-pip; PYBIN=python3; fi
mkdir -p "$APP"
cp "$ROOT"/web/app.py "$ROOT"/web/validation.py "$ROOT"/web/requirements.txt "$APP"/
rm -rf "$APP/frontend"; cp -r "$ROOT/frontend" "$APP/frontend"
$PYBIN -m venv "$APP/venv"; "$APP/venv/bin/pip" install -r "$APP/requirements.txt"
[ -f /etc/web.env ] || install -m 644 "$ROOT/web/web.env.example" /etc/web.env
cat > /etc/systemd/system/stockfish-web.service <<UNIT
[Unit]
Description=Chess analysis web API
After=network-online.target

[Service]
EnvironmentFile=/etc/web.env
WorkingDirectory=$APP
ExecStart=$APP/venv/bin/gunicorn -w 2 --threads 4 -b 0.0.0.0:80 app:app
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload; systemctl enable stockfish-web.service
# 組員 1 的 UserData 先寫好 /etc/web.env 再執行本腳本，腳本結束後不會再啟動服務，所以這裡直接啟動
systemctl restart stockfish-web.service
echo "完成。服務已啟動（/etc/web.env 由 UserData 寫入）；ALB health check 路徑 /health。"

#!/usr/bin/env bash
# 在「有網路」的暫時 EC2（Amazon Linux 2023 / Ubuntu）上執行，之後由組員 1 打包 AMI。
# Worker 在無 NAT 的 private subnet，開機時不能再安裝任何東西，所以全部在這裡裝好。
# 用法：sudo bash worker/install_worker.sh   （在 repo 根目錄執行；組員 1 的 build_worker_ami.sh 會這樣呼叫）
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
APP=/opt/worker
SF_URL="${SF_URL:-https://github.com/official-stockfish/Stockfish/releases/download/sf_19/stockfish-linux-x86-64-universal.tar.gz}"

if command -v dnf >/dev/null; then dnf install -y python3.12 python3.12-pip tar gzip; PYBIN=python3.12
else apt-get update && apt-get install -y python3 python3-venv python3-pip tar curl; PYBIN=python3; fi

mkdir -p "$APP"
cp "$SRC"/worker.py "$SRC"/analysis.py "$SRC"/requirements.txt "$APP"/
$PYBIN -m venv "$APP/venv"
"$APP/venv/bin/pip" install -r "$APP/requirements.txt"

# Stockfish（x86-64 universal 版，執行時自動選 CPU 指令集）
TMP="$(mktemp -d)"; curl -fL "$SF_URL" -o "$TMP/sf.tar.gz"; tar -xzf "$TMP/sf.tar.gz" -C "$TMP"
install -m 755 "$(find "$TMP" -type f -name 'stockfish-*' ! -name '*.tar.gz' | head -1)" /usr/local/bin/stockfish
rm -rf "$TMP"
echo -e "uci\nquit" | /usr/local/bin/stockfish | grep -q uciok

[ -f /etc/worker.env ] || install -m 644 "$SRC/worker.env.example" /etc/worker.env

cat > /etc/systemd/system/stockfish-worker.service <<UNIT
[Unit]
Description=Stockfish SQS worker
After=network-online.target

[Service]
EnvironmentFile=/etc/worker.env
WorkingDirectory=$APP
ExecStart=$APP/venv/bin/python $APP/worker.py
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable stockfish-worker.service
echo "完成。請編輯 /etc/worker.env 後 systemctl start stockfish-worker（AMI 打包時不需啟動；Launch Template 開機會寫入 /etc/worker.env 並 restart 服務）。"

#!/usr/bin/env bash
set -e

if [ -d ".venv" ]; then
  source .venv/bin/activate
fi

for cmd in ffmpeg ffprobe; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "Error: $cmd tidak ditemukan. Jalankan ./install_ubuntu.sh terlebih dahulu."
    exit 1
  fi
done

HOST="${HOST:-0.0.0.0}"
PORT="${PORT:-8080}"

echo "========================================="
echo " shinshort server siap dijalankan"
echo " Lokal    : http://localhost:${PORT}"
if command -v tailscale >/dev/null 2>&1; then
  TS_IP=$(tailscale ip -4 2>/dev/null | head -n1 || true)
  if [ -n "$TS_IP" ]; then
    echo " Tailscale: http://${TS_IP}:${PORT}"
  fi
fi
echo "========================================="

exec uvicorn app.main:app --host "$HOST" --port "$PORT"

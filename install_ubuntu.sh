#!/usr/bin/env bash
set -e

echo "[1/4] Updating apt and installing system packages..."
sudo apt-get update -y || apt-get update -y
sudo apt-get install -y ffmpeg python3 python3-venv python3-pip fonts-dejavu-core || \
  apt-get install -y ffmpeg python3 python3-venv python3-pip fonts-dejavu-core

# Optional Noto Sans font
sudo apt-get install -y fonts-noto-core 2>/dev/null || apt-get install -y fonts-noto-core 2>/dev/null || true

echo "[2/4] Creating Python virtual environment (.venv)..."
python3 -m venv .venv
source .venv/bin/activate

echo "[3/4] Upgrading pip..."
pip install --upgrade pip

echo "[4/4] Installing Python dependencies..."
pip install fastapi "uvicorn[standard]" pydantic python-multipart edge-tts jinja2 pytest

if ! pip install opencv-python-headless; then
  echo "PERINGATAN: opencv-python-headless gagal terpasang di ARM64 ini."
  echo "shinshort tetap berjalan normal dengan fallback offset_x=0.0."
fi

echo "Instalasi selesai! Jalankan ./run.sh untuk memulai server."

#!/usr/bin/env bash
set -e

echo "[1/5] Updating apt and installing system packages..."
sudo apt-get update -y || apt-get update -y
sudo apt-get install -y ffmpeg python3 python3-venv python3-pip fonts-dejavu-core curl || \
  apt-get install -y ffmpeg python3 python3-venv python3-pip fonts-dejavu-core curl

sudo apt-get install -y fonts-noto-core 2>/dev/null || apt-get install -y fonts-noto-core 2>/dev/null || true

echo "[2/5] Creating Python virtual environment (.venv)..."
python3 -m venv .venv
source .venv/bin/activate

echo "[3/5] Upgrading pip & installing core dependencies..."
pip install --upgrade pip
pip install fastapi "uvicorn[standard]" pydantic python-multipart edge-tts jinja2 python-dotenv pillow httpx pytest

echo "[4/5] Installing optional ARM64 packages..."
if ! pip install opencv-python-headless; then
  echo "PERINGATAN: opencv-python-headless gagal terpasang. Fallback offset_x=0.0 tetap aktif."
fi
if ! pip install google-genai; then
  echo "PERINGATAN: google-genai gagal terpasang. Mode AI Gemini opsional dinonaktifkan."
fi

echo "[5/5] Downloading optional lbpcascade_animeface.xml..."
mkdir -p assets
curl -fsSL --max-time 15 \
  "https://raw.githubusercontent.com/nagadomi/lbpcascade_animeface/master/lbpcascade_animeface.xml" \
  -o assets/lbpcascade_animeface.xml || echo "PERINGATAN: Gagal unduh lbpcascade_animeface.xml, fallback motion tracker aktif."

echo "Instalasi v2 selesai! Jalankan ./run.sh untuk memulai server."

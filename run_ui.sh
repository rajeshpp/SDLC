#!/usr/bin/env bash
set -e

echo ""
echo "============================================================"
echo "  SDLC Nova Bedrock Framework - Launching UI"
echo "============================================================"
echo ""

echo "[1/2] Installing / verifying dependencies..."
pip install -r requirements.txt -q

echo ""
echo "[2/2] Starting server..."
echo ""
echo "  Open your browser at: http://localhost:8080"
echo "  Press CTRL+C to stop the server"
echo ""

python ui_app.py

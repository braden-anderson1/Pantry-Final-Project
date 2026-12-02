#!/bin/zsh
# Double-click (macOS) to start Pantry for the live demo. Leave this window open while presenting.
cd "$(dirname "$0")/.." || exit 1
if curl -s -o /dev/null http://127.0.0.1:7860/; then
  echo "Pantry is already running."; open http://127.0.0.1:7860; exit 0
fi
if [ ! -x .venv/bin/python ]; then
  echo "No .venv found. Set it up first (see the README's Setup section)."; read; exit 1
fi
echo "Starting Pantry… (close this window to stop it)"
( for i in {1..60}; do sleep 1; curl -s -o /dev/null http://127.0.0.1:7860/ && { open http://127.0.0.1:7860; break; }; done ) &
.venv/bin/python run.py

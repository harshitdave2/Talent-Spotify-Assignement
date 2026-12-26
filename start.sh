#!/bin/bash
set -eu
uvicorn api:app --host 127.0.0.1 --port 8000 &
api=$!
ui=""
trap 'kill "$api" ${ui:-} 2>/dev/null || true' EXIT
trap 'exit 0' TERM INT
python - <<'PY'
import os, time, urllib.request
for _ in range(int(os.getenv("API_WAIT", "90"))):
    try:
        with urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=2):
            break
    except OSError:
        time.sleep(1)
else:
    raise SystemExit("API did not become ready")
PY
streamlit run app.py --server.port "${PORT:-8501}" --server.address 0.0.0.0 --server.headless true \
  --server.maxUploadSize "${MAX_MB:-10}" --server.fileWatcherType none --browser.gatherUsageStats false &
ui=$!
wait -n "$api" "$ui"
exit 1

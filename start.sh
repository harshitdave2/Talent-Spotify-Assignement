
#!/bin/sh
# Single-container start for small hosts (e.g. Render free: 0.1 CPU, 512 MB).
# 1) API on localhost only. 2) Wait until it has loaded the embedding model. 3) Then start the UI.
# Starting both at once starves the CPU, so the UI's JavaScript files time out in the browser.
uvicorn api:app --host 127.0.0.1 --port 8000 &
python - <<'PY'
import os, time, urllib.request
for _ in range(int(os.getenv("API_WAIT", "240"))):
    try:
        urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=2)
        break
    except Exception:
        time.sleep(1)
PY
exec streamlit run app.py --server.port "${PORT:-8501}" --server.address 0.0.0.0 --server.headless true \
  --server.fileWatcherType none --browser.gatherUsageStats false
 
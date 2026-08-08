#!/usr/bin/env bash
# Dev bootstrap — safe to re-run any time the sandbox was wiped:
# reinstalls Python + Node deps if missing, (re)builds the frontend if
# dist/ is gone, and starts backend (:8000) + preview (:5173) detached.
set -u
cd /home/user

# ---- sandbox ALWAYS runs the dev stack ------------------------------------
# .env files on disk now carry the owner's real Mac/Vercel config — real env
# vars outrank .env (pydantic-settings + Vite), so these exports keep this
# sandbox on the in-memory DB and dev-login no matter what .env contains.
export MONGODB_URI=mongomock://demo
export MONGODB_DB=rowdys_den
export CORS_ORIGINS=http://localhost:5173,http://localhost:5400
export GOOGLE_CLIENT_ID=
export JWT_SECRET=dev-only-insecure-secret-change-me
export JWT_EXPIRE_DAYS=14
export MASTER_ADMIN_EMAILS=master@rowdys.dev
export AUTH_DISABLED=false
export AUTH_DEV_MODE=true
export TRIAL_DAYS=14
export SMTP_HOST=
export VITE_API_URL=/api
export VITE_GOOGLE_CLIENT_ID=
export VITE_AUTH_DEV_MODE=true

echo "[1/4] python deps"
python3 -c "import fastapi, uvicorn, motor, mongomock_motor" 2>/dev/null || \
  python3 -m pip install -q -r backend/requirements.txt

echo "[2/4] node deps"
[ -d frontend/node_modules ] || (cd frontend && npm install --no-audit --no-fund)

echo "[3/4] frontend build"
[ -d frontend/dist ] || (cd frontend && npm run build >/dev/null)

echo "[4/4] servers"
pgrep -f "run.py" >/dev/null || \
  (cd /home/user/backend && setsid nohup python3 run.py > /tmp/rowdys-api.log 2>&1 < /dev/null &)
pgrep -f "vite preview" >/dev/null || \
  (cd /home/user/frontend && setsid nohup npm run preview > /tmp/rowdys-preview.log 2>&1 < /dev/null &)

sleep 4
curl -s -o /dev/null -w "backend  :8000 -> %{http_code}\n" http://127.0.0.1:8000/api/health
curl -s -o /dev/null -w "preview  :5173 -> %{http_code}\n" http://127.0.0.1:5173/

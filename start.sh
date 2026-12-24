#!/bin/bash
# Athlete dashboard. Runs in Docker by default.
#
#   ./start.sh            start it (Docker)
#   ./start.sh --stop     stop it
#   ./start.sh --logs     follow the container logs
#   ./start.sh --rebuild  rebuild the image, then start
#   ./start.sh --local    run with python instead of Docker
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

MODE=docker
REBUILD=0
ARGS=()
while [ $# -gt 0 ]; do
    case "$1" in
        --local|--python) MODE=local; shift ;;
        --docker)  MODE=docker;  shift ;;
        --stop)    MODE=stop;    shift ;;
        --logs)    MODE=logs;    shift ;;
        --rebuild) REBUILD=1;    shift ;;
        -h|--help) sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) ARGS+=("$1"); shift ;;
    esac
done

compose() {
    if docker compose version >/dev/null 2>&1; then docker compose "$@"
    elif command -v docker-compose >/dev/null 2>&1; then docker-compose "$@"
    else return 127; fi
}

docker_ready() {
    command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1
}

run_local() {
    command -v python3 >/dev/null 2>&1 || {
        echo "python3 not found either. Install Docker Desktop or Python." >&2; exit 1; }
    if [ ! -x .venv/bin/python ]; then
        echo "First run — creating the virtual environment…"
        python3 -m venv .venv
    fi
    if ! ./.venv/bin/python -c "import garmin_personal_api" >/dev/null 2>&1; then
        echo "Installing dependencies…"
        ./.venv/bin/python -m pip install --quiet --upgrade pip
        ./.venv/bin/python -m pip install --quiet -r requirements.txt
    fi
    exec ./.venv/bin/python -m baseline.dashboard.server ${ARGS[@]+"${ARGS[@]}"}
}

case "$MODE" in
stop) compose down; exit 0 ;;
logs) compose logs -f; exit 0 ;;
local) run_local ;;
esac

# ---- docker (default) ----
if ! docker_ready; then
    echo "Docker isn't running — falling back to python for this run."
    echo "(Start Docker Desktop and run ./start.sh again to use the container.)"
    echo
    run_local
fi

mkdir -p data
# Carry an existing key into the container on first run.
if [ -z "${GARMIN_PERSONAL_API_KEY:-}" ] && [ ! -f .env ]; then
    host_key="$HOME/.config/garmin/connect-personal-api-key"
    container_key="data/.config/garmin/connect-personal-api-key"
    if [ -s "$host_key" ] && [ ! -s "$container_key" ]; then
        mkdir -p "$(dirname "$container_key")"
        cp "$host_key" "$container_key"
        chmod 600 "$container_key"
        echo "Copied your API key into ./data for the container."
    fi
fi

[ "$REBUILD" = "1" ] && compose build --no-cache
compose up -d --build

echo
echo "  Dashboard   http://127.0.0.1:8765/"
echo "  Logs        ./start.sh --logs"
echo "  Stop        ./start.sh --stop"
echo
echo "  Apple Health export? Drop export.zip in ./data and an Import button appears."

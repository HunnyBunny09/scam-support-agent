#!/bin/bash
# Starts the SelamatPay simulator on macOS (also works on Linux).
# Run it from Terminal:   bash system_start.command
cd "$(dirname "$0")" || exit 1
PATH="$PATH:/usr/local/bin:/opt/homebrew/bin:$HOME/.docker/bin"
URL=http://localhost:8100

pause() { if [ -t 0 ]; then read -r -p "Press Return to close..."; fi; }
fail() { echo "ERROR: $1"; echo; pause; exit 1; }

echo "Checking Docker..."
docker compose version >/dev/null 2>&1 || fail "Docker was not found. Install Docker Desktop, then run this again."
if ! docker ps >/dev/null 2>&1; then
    echo "Docker is not running. Trying to start Docker Desktop..."
    open -a Docker >/dev/null 2>&1
    for _ in $(seq 1 60); do
        docker ps >/dev/null 2>&1 && break
        sleep 2
    done
    docker ps >/dev/null 2>&1 || fail "Docker is not running. Start Docker Desktop, wait for 'Engine running', then run this again."
fi

[ -f .env ] || cp .env.example .env || fail "Could not prepare the .env file."
if grep -q '^SIM_TOKEN=[[:space:]]*$' .env; then
    TOKEN="$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
    awk -v t="$TOKEN" '/^SIM_TOKEN=[ \t\r]*$/ { cr = ($0 ~ /\r$/) ? "\r" : ""; print "SIM_TOKEN=" t cr; next } { print }' .env > .env.tmp \
        && mv .env.tmp .env || fail "Could not prepare the .env file."
fi

if [ -f selamatpay-sim-image.tar ]; then
    docker load -i selamatpay-sim-image.tar || fail "The image could not be loaded."
else
    docker image inspect selamatpay-sim-student:1.0 >/dev/null 2>&1 || fail "selamatpay-sim-image.tar is missing from this folder. Download the student package again."
fi

echo "Starting the system..."
docker compose up -d --force-recreate || fail "The system could not be started. Check that port 8100 is free."

echo "Waiting for the system to be ready..."
ready=""
for _ in $(seq 1 40); do
    if curl -s -f -o /dev/null --max-time 3 http://127.0.0.1:8100/health; then ready=1; break; fi
    sleep 3
done
if [ -z "$ready" ]; then
    docker compose logs --tail 30 sim
    fail "The system did not respond in time. Check that no other program is using port 8100."
fi

[ -z "$NO_BROWSER" ] && command -v open >/dev/null 2>&1 && open "$URL/cases"
echo
echo "The simulator is running at $URL"
echo "Start with the Case monitor: $URL/cases    Connect your agent: $URL/setup"
echo "To stop it, open Terminal in this folder and run:  docker compose down"
echo
pause

#!/usr/bin/env bash
# One-time setup of the Copilot Factory POC on an Ubuntu 24.04 x86_64 VPS. Safe to re-run.
# Run as the normal user that will own the experiment (not root). It uses sudo where needed.
#   bash deploy/vps-setup.sh
set -euo pipefail

# Pins: keep in step with experiment/protocol.yaml
HARNESS_REPO=https://github.com/microsoft/SWE-bench-Live
HARNESS_COMMIT=afac77f2ce908ed37bc60ad0d42e7815a7589525
LAUNCH_COMMIT=c4b623d930f3728e5338664bb634021b98492cbf

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
[ "$(id -u)" -ne 0 ] || { echo "run as a normal user, not root" >&2; exit 1; }
[ "$(uname -m)" = "x86_64" ] || { echo "x86_64 required: task images are amd64" >&2; exit 1; }

echo "== 1/7 packages"
sudo apt-get update -y
sudo apt-get install -y --no-install-recommends git curl ca-certificates build-essential xz-utils jq

echo "== 2/7 never sleep: a suspended host stops the run clocks (this broke a run on the Mac)"
sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target
gsettings set org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type 'nothing' 2>/dev/null || true
gsettings set org.gnome.desktop.session idle-delay 0 2>/dev/null || true

echo "== 3/7 docker"
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sudo sh
fi
sudo usermod -aG docker "$USER"
sudo systemctl enable --now docker
if ! docker info >/dev/null 2>&1; then
  echo "Docker works for you only after a new login (docker group). Log out and in, then re-run this script."
  exit 0
fi

echo "== 4/7 uv and Python 3.12"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
uv python install 3.12

echo "== 5/7 pinned SWE-bench-Live harness"
mkdir -p vendor
if [ ! -d vendor/SWE-bench-Live/.git ]; then git clone "$HARNESS_REPO" vendor/SWE-bench-Live; fi
git -C vendor/SWE-bench-Live fetch --quiet origin
git -C vendor/SWE-bench-Live checkout --quiet "$HARNESS_COMMIT"
git -C vendor/SWE-bench-Live submodule update --init --quiet
test "$(git -C vendor/SWE-bench-Live/launch rev-parse HEAD)" = "$LAUNCH_COMMIT" || {
  echo "launch submodule is not at the pinned commit $LAUNCH_COMMIT" >&2; exit 1; }

echo "== 6/7 python environment"
uv sync --extra dev
uv pip install -e vendor/SWE-bench-Live

echo "== 7/7 config, host record, service"
if [ ! -f .env ]; then
  cp .env.example .env
  sed -i 's/^# POC_WORKERS=2/POC_WORKERS=2/; s/^# POC_RUN_CPUS=4/POC_RUN_CPUS=4/; s/^# POC_RUN_MEMORY=16g/POC_RUN_MEMORY=16g/' .env
  chmod 600 .env
  echo "created .env: add COPILOT_GITHUB_TOKEN yourself (nano .env). Never paste it into chat or git."
fi
{
  echo "recorded: $(date -u +%FT%TZ)"
  echo "cpu: $(nproc) vCPU, $(lscpu | awk -F: '/Model name/{gsub(/^ +/,"",$2);print $2}')"
  echo "memory: $(free -g | awk '/Mem:/{print $2}') GB"
  echo "disk: $(df -h --output=size / | tail -1 | tr -d ' ')"
  echo "os: $(lsb_release -ds)  kernel $(uname -r)"
  echo "docker: $(docker --version)"
} > experiment/host-spec.txt

sed "s#__ROOT__#$ROOT#g; s#__USER__#$USER#g" deploy/factory-poc.service | sudo tee /etc/systemd/system/factory-poc.service >/dev/null
sudo systemctl daemon-reload

echo
echo "Setup done. Next: see docs/vps-runbook.md (token, load-tasks, build images, preflight, first run)."

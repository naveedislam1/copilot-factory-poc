#!/usr/bin/env bash
# Host prerequisites for the Copilot Factory POC on Ubuntu 24.04 x86_64. Needs no repo checkout.
# Safe to re-run. Run as the normal user (uses sudo). Then deploy the code from GitHub (docs/vps-runbook.md).
set -euo pipefail
[ "$(id -u)" -ne 0 ] || { echo "run as a normal user, not root" >&2; exit 1; }
[ "$(uname -m)" = "x86_64" ] || { echo "x86_64 required: task images are amd64" >&2; exit 1; }

echo "== 1/5 packages"
# Ubuntu Desktop installs can leave the install CD as an apt source, which makes apt-get update fail.
sudo sed -i '/cdrom/ s/^/# /' /etc/apt/sources.list 2>/dev/null || true
sudo apt-get update -y
sudo apt-get install -y --no-install-recommends git curl ca-certificates build-essential xz-utils jq openssh-client

echo "== 2/5 never sleep: a suspended host stops the run clocks"
sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target
gsettings set org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type 'nothing' 2>/dev/null || true
gsettings set org.gnome.desktop.session idle-delay 0 2>/dev/null || true

echo "== 3/5 docker engine (official apt repository)"
if ! command -v docker >/dev/null; then
  sudo install -m 0755 -d /etc/apt/keyrings
  sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  sudo chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
    | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
  sudo apt-get update -y
  sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
sudo usermod -aG docker "$USER"
sudo systemctl enable --now docker

echo "== 4/5 uv and Python 3.12"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
uv python install 3.12

echo "== 5/5 checks"
sudo docker run --rm hello-world >/dev/null && echo "docker ok (as root)"
echo "git $(git --version | cut -d' ' -f3), uv $(uv --version | cut -d' ' -f2), $(nproc) vCPU, $(free -g | awk '/Mem:/{print $2}') GB RAM, $(df -h --output=avail / | tail -1 | tr -d ' ') free"
echo
echo "Prerequisites done. Log out and back in (docker group), then check: docker run --rm hello-world"

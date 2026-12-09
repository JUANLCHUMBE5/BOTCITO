#!/usr/bin/env bash
set -euo pipefail

echo "ERROR: esta versión usa MetaTrader5, que requiere Windows y MT5 Desktop."
echo "El despliegue Linux/systemd queda conservado sólo como referencia histórica."
exit 1

sudo apt update
sudo apt install -y python3 python3-venv python3-pip git

mkdir -p /home/ubuntu/xrp-trading-bot
cd /home/ubuntu/xrp-trading-bot

python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

echo "Instalación base completada."

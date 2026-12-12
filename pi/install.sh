#!/usr/bin/env bash
# PVDB Print Helper – Pi-editie: installeren of bijwerken op een Raspberry Pi (Raspberry Pi OS Bookworm, 64-bit).
#
# Gebruik (als de normale gebruiker, niet als root):
#   curl -fsSL https://raw.githubusercontent.com/pvdbcomputers/pvdb-print-helper/main/pi/install.sh | bash -s -- \
#     --site https://kaatjejanszundert.nl --sleutel SLEUTEL --printer 192.168.1.50 --breedte 48 \
#     --keuken "https://kaatjejanszundert.nl/?kjb_keuken=CODE"
#
# Alle opties zijn optioneel; wat je weglaat stel je later in op http://127.0.0.1:51888 (op de Pi zelf).
#   --site      website waar de bestellingen vandaan komen (automatisch printen)
#   --sleutel   de printsleutel (WordPress → Broodjes → Instellingen → Printen)
#   --printer   IP-adres van de netwerk-bonnenprinter (poort 9100) of /dev/usb/lp0
#   --breedte   48 (TM-T20), 42 (TM-T88) of 32 (58 mm)
#   --keuken    keukenscherm-link: de Pi start dan schermvullend in het keukenscherm (kiosk)
set -euo pipefail

SITE=""; SLEUTEL=""; PRINTER=""; BREEDTE=""; KEUKEN=""
while [ $# -gt 0 ]; do
  case "$1" in
    --site) SITE="${2%/}"; shift 2 ;;
    --sleutel) SLEUTEL="$2"; shift 2 ;;
    --printer) PRINTER="$2"; shift 2 ;;
    --breedte) BREEDTE="$2"; shift 2 ;;
    --keuken) KEUKEN="$2"; shift 2 ;;
    *) echo "Onbekende optie: $1"; exit 1 ;;
  esac
done

if [ "$(id -u)" = "0" ]; then echo "Start dit als de normale gebruiker (niet met sudo); het script vraagt zelf om sudo."; exit 1; fi
GEBRUIKER="$(id -un)"
MAP=/opt/pvdb-print-helper
REPO=https://github.com/pvdbcomputers/pvdb-print-helper.git

echo "== Pakketten installeren"
PAKKETTEN="git python3 python3-pil"
if [ -n "$KEUKEN" ]; then
  if apt-cache show chromium >/dev/null 2>&1; then PAKKETTEN="$PAKKETTEN chromium"; else PAKKETTEN="$PAKKETTEN chromium-browser"; fi
fi
sudo apt-get update -qq
sudo apt-get install -y -qq $PAKKETTEN

echo "== Print Helper ophalen naar $MAP"
if [ -d "$MAP/.git" ]; then
  git -C "$MAP" fetch --tags --force -q origin
else
  sudo mkdir -p "$MAP"
  sudo chown "$GEBRUIKER":"$GEBRUIKER" "$MAP"
  git clone -q "$REPO" "$MAP"
fi
TAG="$(git -C "$MAP" tag --sort=-v:refname | head -n1)"
git -C "$MAP" checkout -q -f "${TAG:-main}"
echo "   versie: ${TAG:-main}"

echo "== Toegang tot USB-printers (groep lp)"
sudo usermod -aG lp "$GEBRUIKER"

echo "== Instellingen"
SITE="$SITE" SLEUTEL="$SLEUTEL" PRINTER="$PRINTER" BREEDTE="$BREEDTE" python3 - <<'PY'
import json, os
map_ = os.path.expanduser('~/PVDBPrintHelper'); os.makedirs(map_, exist_ok=True)
pad = os.path.join(map_, 'instellingen.json')
cfg = {}
if os.path.isfile(pad):
    with open(pad, encoding='utf-8') as f:
        cfg = json.load(f)
site, sleutel, printer, breedte = (os.environ.get(k, '').strip() for k in ('SITE', 'SLEUTEL', 'PRINTER', 'BREEDTE'))
cfg.setdefault('herkomsten', [])
if site:
    cfg['ophalen'] = site
    if site not in cfg['herkomsten']:
        cfg['herkomsten'].append(site)
if sleutel:
    cfg['token'] = sleutel
if printer:
    cfg.setdefault('apparaten', {})['Bonnenprinter'] = printer
    cfg['printer'] = 'Bonnenprinter'
    cfg.setdefault('soorten', {})['Bonnenprinter'] = 'bon'
    if breedte in ('32', '42', '48'):
        cfg.setdefault('breedtes', {})['Bonnenprinter'] = int(breedte)
cfg.setdefault('donker', True)
with open(pad, 'w', encoding='utf-8') as f:
    json.dump(cfg, f, indent=2)
print('   ' + pad)
PY

echo "== Dienst (start automatisch mee met de Pi)"
sudo tee /etc/systemd/system/pvdb-print-helper.service >/dev/null <<UNIT
[Unit]
Description=PVDB Print Helper (Pi-editie)
After=network-online.target
Wants=network-online.target

[Service]
User=$GEBRUIKER
SupplementaryGroups=lp
Environment=HOME=$(getent passwd "$GEBRUIKER" | cut -d: -f6)
WorkingDirectory=$MAP
ExecStart=/usr/bin/python3 $MAP/pvdb_print_helper.py
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable -q pvdb-print-helper
sudo systemctl restart pvdb-print-helper

if [ -n "$KEUKEN" ]; then
  echo "== Keukenscherm als kiosk"
  BROWSER="$(command -v chromium || command -v chromium-browser)"
  REGEL="$BROWSER --kiosk --noerrdialogs --disable-infobars --no-first-run --password-store=basic --check-for-update-interval=31536000 --disable-session-crashed-bubble '$KEUKEN' &"
  if command -v raspi-config >/dev/null 2>&1; then
    sudo raspi-config nonint do_boot_behaviour B4 || true   # bureaublad, automatisch inloggen
    sudo raspi-config nonint do_blanking 1 || true          # scherm niet op zwart
  fi
  # labwc (standaard op Raspberry Pi OS Bookworm)
  mkdir -p ~/.config/labwc
  touch ~/.config/labwc/autostart
  sed -i '/# pvdb-keuken$/d' ~/.config/labwc/autostart
  echo "$REGEL # pvdb-keuken" >> ~/.config/labwc/autostart
  # wayfire (oudere Bookworm-installaties)
  if [ -f ~/.config/wayfire.ini ]; then
    sed -i '/^pvdb_keuken = /d' ~/.config/wayfire.ini
    grep -q '^\[autostart\]' ~/.config/wayfire.ini || printf '\n[autostart]\n' >> ~/.config/wayfire.ini
    sed -i "/^\[autostart\]/a pvdb_keuken = ${REGEL% &}" ~/.config/wayfire.ini
  fi
fi

sleep 2
if curl -fs http://127.0.0.1:51888/status >/dev/null; then
  echo
  echo "Klaar. De Print Helper draait (${TAG:-main})."
  echo "Instellingen: http://127.0.0.1:51888 (op de Pi), of vanaf je eigen pc:"
  echo "  ssh -L 51888:127.0.0.1:51888 $GEBRUIKER@$(hostname -I | awk '{print $1}')   en open dan http://127.0.0.1:51888"
  [ -n "$KEUKEN" ] && echo "Herstart de Pi (sudo reboot) om het keukenscherm te starten."
else
  echo "De dienst draait niet. Bekijk: journalctl -u pvdb-print-helper -n 50"
  exit 1
fi

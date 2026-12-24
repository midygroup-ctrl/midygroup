#!/bin/bash
# jejuhow.com: sets up the small updater on the web server, once. Run it on the server:
#   curl -fsSL https://raw.githubusercontent.com/midygroup-ctrl/midygroup/jejuhow-update/setup.sh | bash              sets it up and puts the confirmed updates in place
#   curl -fsSL https://raw.githubusercontent.com/midygroup-ctrl/midygroup/jejuhow-update/setup.sh | bash -s remove    takes the updater away again; the website stays as it is
# What it sets up: /opt/jejuhow-updater/update.py and a timer that starts it every five minutes. The program may write only into the web folder of
# jejuhow.com and into /var/lib/jejuhow-updater (copies of the old files). It takes updates only from the owner's GitHub repository, and only data, no programs for the server.
main() {
  set -uo pipefail; umask 022
  local base=${BASE:-https://raw.githubusercontent.com/midygroup-ctrl/midygroup/jejuhow-update} sum=9a2bb7c794d81a4d1757f69b413c951fd535fbfc9544fb4619285092ca28d58a S=sudo web n i last tmp unit=/etc/systemd/system/jejuhow-updater home=/var/lib/jejuhow-updater py
  say() { echo; echo ">>> $*"; }
  box() { echo; echo "############################################################"; for n in "$@"; do echo "#  $n"; done; echo "############################################################"; }
  bad() { box "STOP - $*" "Please send a picture of this window."; exit 1; }
  [ "$(id -u)" = 0 ] && S=''; if [ -n "$S" ]; then sudo -n true 2>/dev/null || bad "this user has no sudo right"; fi
  if [ "${1:-}" = remove ]; then
    $S systemctl disable --now jejuhow-updater.timer 2>/dev/null; $S rm -f $unit.timer $unit.service; $S rm -rf /opt/jejuhow-updater; $S systemctl daemon-reload
    box "REMOVED. The website stays as it is." "The copies of the old files are still in $home."; exit 0; fi
  for n in curl python3 sha256sum systemctl; do command -v $n >/dev/null || bad "the program $n is missing on this server"; done; [ -d /run/systemd/system ] || bad "this server does not run systemd"; py=$(command -v python3)
  say "1 of 4  getting the updater"
  tmp=$(mktemp) && curl -fsSL --retry 3 -m 120 -o "$tmp" "$base/update.py" || bad "the updater could not be downloaded"
  [ "$(sha256sum < "$tmp" | cut -c1-64)" = "$sum" ] || bad "the download is not the expected one (wait five minutes and try again)"
  $S install -D -m 755 -o root -g root "$tmp" /opt/jejuhow-updater/update.py && $S install -d -m 755 -o root -g root $home || bad "the updater could not be installed"; rm -f "$tmp"
  say "2 of 4  looking for the folder of the website"
  web=$($S env ${JU_SITE:+JU_SITE=$JU_SITE} "$py" -I /opt/jejuhow-updater/update.py find | tail -1); [ -n "$web" ] && [ -f "$web/sw.js" ] || bad "the folder of the website was not found"; echo "    $web"
  echo "$web" | $S tee $home/web.txt > /dev/null
  say "3 of 4  setting up the timer (every five minutes)"
  service() { cat <<U
[Unit]
Description=jejuhow.com: puts confirmed updates of the website in place
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=$py -I /opt/jejuhow-updater/update.py run
TimeoutStartSec=3600
Nice=10
${JU_BASE:+Environment=JU_BASE=$JU_BASE}
${JU_SITE:+Environment=JU_SITE=$JU_SITE}
$1
U
  }
  # the limits: the whole server is read-only for the program, except the web folder and its own folder
  local walls="ProtectSystem=strict
ReadWritePaths=\"$web\" $home
ProtectHome=read-only
InaccessiblePaths=-/root -/etc/ssh -/etc/letsencrypt -/etc/ssl/private -/etc/shadow
PrivateTmp=yes
PrivateDevices=yes
NoNewPrivileges=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
CapabilityBoundingSet=CAP_CHOWN CAP_DAC_OVERRIDE CAP_FOWNER"
  service "$walls" | $S tee $unit.service > /dev/null
  printf '%s\n' '[Unit]' 'Description=jejuhow.com: looks for confirmed updates every five minutes' '' '[Timer]' 'OnCalendar=*:0/5' 'RandomizedDelaySec=20' '' '[Install]' 'WantedBy=timers.target' | $S tee $unit.timer > /dev/null
  $S systemctl daemon-reload || bad "the timer could not be set up"
  say "4 of 4  putting the confirmed updates in place - 1 to 10 minutes, please leave this window open"
  $S systemctl start --no-block jejuhow-updater.service; sleep 2
  while :; do case $($S systemctl show -p ActiveState --value jejuhow-updater.service) in activating|active|reloading|deactivating) printf '.'; sleep 3;; *) break;; esac; done; echo
  n=$($S systemctl show -p ExecMainStatus --value jejuhow-updater.service); $S journalctl -u jejuhow-updater.service -n 12 --no-pager -o cat 2>/dev/null | grep -v '^$' | grep -v 'systemd\|Consumed\|Deactivated' | tail -8
  [ "$n" = 0 ] || { $S systemctl show -p Result -p ExecMainStatus jejuhow-updater.service; bad "see the lines above. The timer is not switched on"; }
  $S systemctl enable --now jejuhow-updater.timer 2>/dev/null && [ "$($S systemctl is-active jejuhow-updater.timer)" = active ] || bad "the timer could not be switched on"
  $S grep -q '"done": \[$' $home/state.json 2>/dev/null || bad "no update was put in place yet, see the lines above"
  box "FINISHED. The website is up to date and the updater is set up." "You can close this window."
}
main "$@"

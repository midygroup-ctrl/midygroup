#!/bin/bash
# nyujoohaen.com: sets up the small updater on the web server, once. Run it on the server of nyujoohaen.com:
#   curl -fsSL https://raw.githubusercontent.com/midygroup-ctrl/midygroup/nyujoohaen-update/setup.sh | bash              sets it up and puts the confirmed updates in place
#   curl -fsSL https://raw.githubusercontent.com/midygroup-ctrl/midygroup/nyujoohaen-update/setup.sh | bash -s remove    takes the updater away again; the website stays as it is
# On any other server it stops and leaves nothing behind.
# What it sets up: /opt/nyujoohaen-updater/update.py and a timer that starts it every five minutes. The program may write only into the web folder of
# nyujoohaen.com and into /var/lib/nyujoohaen-updater (copies of the old files). It takes updates only from the owner's GitHub repository, and only data, no programs for the server.
main() {
  set -uo pipefail; umask 022
  local base=https://raw.githubusercontent.com/midygroup-ctrl/midygroup/nyujoohaen-update sum=f95a20247075c8465589e05cb0f715f085bb08e33ee7fd55958e883bbefeb605 S=sudo web='' n tmp='' unit=/etc/systemd/system/nyujoohaen-updater home=/var/lib/nyujoohaen-updater prog=/opt/nyujoohaen-updater py
  say() { echo; echo ">>> $*"; }
  box() { echo; echo "############################################################"; for n in "$@"; do echo "#  $n"; done; echo "############################################################"; }
  bad() { [ -n "$tmp" ] && rm -f "$tmp"; box "STOP - $1" "${2:-}" "Please send a picture of this window." "请把这个窗口拍张照片发给 Claude。"; exit 1; }
  [ "$(id -u)" = 0 ] && S=''
  if [ -n "$S" ]; then sudo -n true 2>/dev/null || { echo "Password of this server / 请输入这台服务器的密码（输入时不显示）:"; sudo -v 2>/dev/null < /dev/tty; } || bad "this user has no sudo right" "这个用户没有管理员权限，什么都没有动。"; fi
  if [ "${1:-}" = remove ]; then
    $S systemctl disable --now nyujoohaen-updater.timer 2>/dev/null; $S rm -f $unit.timer $unit.service; $S rm -rf $prog; $S systemctl daemon-reload
    web=$($S cat $home/web.txt 2>/dev/null); [ -n "$web" ] && [ -f "$web/index.html" ] && $S rm -f "$web/update-status.txt"
    box "REMOVED. The website stays as it is." "已经拆掉，网站保持现在的样子。" "The copies of the old files are still in $home."; exit 0; fi
  for n in curl python3 sha256sum systemctl; do command -v $n >/dev/null || bad "the program $n is missing on this server" "这台服务器少一个程序，什么都没有动。"; done
  [ -d /run/systemd/system ] || bad "this server does not run systemd" "这台服务器的系统不合适，什么都没有动。"; py=$(command -v python3)
  say "1 of 4  getting the updater / 下载上传程序"
  tmp=$(mktemp) && curl -fsSL --retry 3 -m 120 -o "$tmp" "$base/update.py" || bad "the updater could not be downloaded" "下载不了，什么都没有动。"
  [ "$(sha256sum < "$tmp" | cut -c1-64)" = "$sum" ] || bad "the download is not the expected one" "下载的不对，什么都没有动。请过五分钟再试一次。"
  say "2 of 4  looking for the folder of nyujoohaen.com / 找官网的文件夹"
  web=$($S "$py" -I "$tmp" find | tail -1); [ -n "$web" ] && [ -f "$web/index.html" ] || bad "nyujoohaen.com was not found on this server, nothing was changed" "这台服务器上没有找到官网，什么都没有动。"
  echo "    $web"
  say "3 of 4  setting up the timer / 设好定时"
  $S install -D -m 755 -o root -g root "$tmp" $prog/update.py && $S install -d -m 755 -o root -g root $home || bad "the updater could not be installed" "装不上，网站没有动。"; rm -f "$tmp"; tmp=''
  echo "$web" | $S tee $home/web.txt > /dev/null
  # the limits: the whole server is read-only for the program, except the web folder and its own folder
  $S tee $unit.service > /dev/null <<U
[Unit]
Description=nyujoohaen.com: puts confirmed updates of the website in place
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=$py -I $prog/update.py run
TimeoutStartSec=3600
Nice=10
ProtectSystem=strict
ReadWritePaths="$web" $home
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
CapabilityBoundingSet=CAP_CHOWN CAP_DAC_OVERRIDE CAP_FOWNER
U
  printf '%s\n' '[Unit]' 'Description=nyujoohaen.com: looks for confirmed updates every five minutes' '' '[Timer]' 'OnCalendar=*:0/5' 'RandomizedDelaySec=20' '' '[Install]' 'WantedBy=timers.target' | $S tee $unit.timer > /dev/null
  $S systemctl daemon-reload || bad "the timer could not be set up" "定时没有设好，网站没有动。"
  say "4 of 4  putting the confirmed updates in place, 1 to 3 minutes / 正在换上您确认过的改动，请不要关窗口"
  $S systemctl start --no-block nyujoohaen-updater.service; sleep 2
  while :; do case $($S systemctl show -p ActiveState --value nyujoohaen-updater.service) in activating|active|reloading|deactivating) printf '.'; sleep 3;; *) break;; esac; done; echo
  n=$($S systemctl show -p ExecMainStatus --value nyujoohaen-updater.service); $S journalctl -u nyujoohaen-updater.service -n 12 --no-pager -o cat 2>/dev/null | grep -v '^$' | grep -v 'systemd\|Consumed\|Deactivated\|^Starting\|^Finished' | tail -8
  [ "$n" = 0 ] || { $S systemctl show --no-pager -p Result -p ExecMainStatus nyujoohaen-updater.service; bad "see the lines above. The timer is not switched on" "没有换成，原来的文件都在。"; }
  $S systemctl enable --now nyujoohaen-updater.timer 2>/dev/null && [ "$($S systemctl is-active nyujoohaen-updater.timer)" = active ] || bad "the timer could not be switched on" "定时没有打开。"
  if $S grep -q '"done": \[$' $home/state.json 2>/dev/null; then box "FINISHED. The website is up to date and the updater is set up." "完成了。官网已经换好，以后的改动会自动换上。" "You can close this window. 可以关掉这个窗口了。"
  else box "SET UP. The update follows by itself within ten minutes." "装好了。改动会在十分钟内自动换上。" "You can close this window. 可以关掉这个窗口了。"; fi
}
main "$@"

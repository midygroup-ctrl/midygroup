#!/bin/bash
# jejuhow.com: gets the prepared update, checks it, makes a backup, replaces the files. Run it on the web server:
#   curl -fsSL https://raw.githubusercontent.com/midygroup-ctrl/midygroup/jejuhow-update/go.sh | bash                 first batch (1,944 files)
#   curl -fsSL https://raw.githubusercontent.com/midygroup-ctrl/midygroup/jejuhow-update/go.sh | bash -s events       Christmas and New Year on the home page (52 files, after the first batch)
#   curl -fsSL https://raw.githubusercontent.com/midygroup-ctrl/midygroup/jejuhow-update/go.sh | bash -s back         puts the old files of the first batch back
#   curl -fsSL https://raw.githubusercontent.com/midygroup-ctrl/midygroup/jejuhow-update/go.sh | bash -s back-events  puts the old files of the events back
main() {
  set -uo pipefail; umask 022
  local base=${BASE:-https://raw.githubusercontent.com/midygroup-ctrl/midygroup/jejuhow-update} sum=0cd8a36be1f74edae33ec3668d5cea79e8a062e8109da350e56aa98e4d5f91ca what=${1:-batch1} kit="$HOME/jejuhow-kit" S=sudo web n last batch act log
  say() { echo; echo ">>> $*"; }
  bad() { echo; echo "############################################################"; echo "#  STOP - $*"; echo "#  ${changed:-The website was not changed.} Please send a picture of this window."; echo "############################################################"; exit 1; }
  case $what in batch1|events) act=go batch=$what;; back) act=back batch=batch1;; back-events) act=back batch=events;; *) bad "unknown word: $what";; esac
  [ "$(id -u)" = 0 ] && S=''; if [ -n "$S" ]; then sudo -n true 2>/dev/null || bad "this user has no sudo right"; fi
  for n in curl python3 sha256sum; do command -v $n >/dev/null || bad "the program $n is missing on this server"; done
  say "1 of 4  getting the update"
  curl -fsSL --retry 3 -m 300 -o "$HOME/jejuhow-kit.zip" "$base/kit-2.zip" || bad "the update could not be downloaded"
  [ "$(sha256sum < "$HOME/jejuhow-kit.zip" | cut -c1-64)" = "$sum" ] || bad "the download is damaged"
  mkdir -p "$kit" && $S python3 -m zipfile -e "$HOME/jejuhow-kit.zip" "$kit" || bad "the update could not be unpacked"
  cd "$kit" || bad "no folder $kit"
  say "2 of 4  looking for the folder of the website"
  $S bash run.sh look < /dev/null | tee look.log 2>/dev/null
  web=$($S bash run.sh look < /dev/null | awk '/^web folder named by the web server: /{p=$0;sub(/^web folder named by the web server: /,"",p)} /this is what visitors see: YES/{print p}' | head -1)
  [ -n "$web" ] || bad "the folder of the website was not found"
  log="$HOME/jejuhow-$what.log"
  if [ $act = go ]; then
    say "3 of 4  trying everything without changing the website"
    $S bash run.sh try "$batch" "$web" < /dev/null 2>&1 | tee "$HOME/jejuhow-try.log"; tail -1 "$HOME/jejuhow-try.log" | grep -q 'TRY OK' || bad "the trial did not pass"
  fi
  changed="See the lines above."
  say "4 of 4  $act $batch - takes 1 to 5 minutes, please leave this window open"
  nohup $S bash run.sh $act "$batch" "$web" > "$log" 2>&1 < /dev/null &
  local pid=$!; while [ -d /proc/$pid ]; do printf '.'; sleep 2; done; echo; last=$(tail -1 "$log")
  if [ $act = go ] && grep -q '^LOOK: not everything was replaced' "$log"; then say "once more"; $S bash run.sh go "$batch" "$web" < /dev/null > "$log" 2>&1; last=$(tail -1 "$log"); fi
  tail -5 "$log"
  if [[ $last == *FINISHED:* || $last == *BACK:* ]]; then echo; echo "############################################################"; echo "#  FINISHED - $batch, $act. You can close this window."; echo "############################################################"
  else bad "see the lines above"; fi
}
main "$@"

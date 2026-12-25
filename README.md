# jejuhow.com: updates of the website

This branch holds the changed files of the website jejuhow.com that its owner has confirmed, and the small programs that put them in place.

- `setup.sh` runs once on the web server. It installs `update.py` and a timer.
- `update.py` looks at `release.json` every five minutes. A new entry is a package with changed web pages. It is checked, the old files are copied, the files are replaced and the website is checked; if it does not answer, the old files are put back. The program takes only web files from here, never commands, and may write only into the web folder of jejuhow.com and its own folder.
- `server.py` holds the settings of the web server for jejuhow.com: own page for wrong addresses, how long files may be kept, packed texts, HTTP/2, safety headers. The owner starts it once by hand. It copies the old settings, tests, compares the other website on the server before and after, and goes back by itself if anything is wrong. Take it back: `sudo python3 -I /opt/jejuhow-server/server.py remove`
- `CHANGELOG.md` (in Chinese) says what each update contains and when it went online.
- `go.sh` with `kit-2.zip` is the way without the timer: one update by hand.

Take it away again: `curl -fsSL https://raw.githubusercontent.com/midygroup-ctrl/midygroup/jejuhow-update/setup.sh | bash -s remove`

No passwords, keys or personal data.

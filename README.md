# jejuhow.com: prepared update

Temporary branch. It holds the changed files of the website jejuhow.com and the program that puts them in place.

- `go.sh` runs on the web server: it downloads `kit.zip`, checks it, looks for the web folder, tries everything without changing the site, makes a backup, replaces the files and checks again. It stops as soon as one file is not the expected one.
- `kit.zip` holds the changes of two updates and `run.sh`.

No passwords, keys or personal data. The branch is deleted when the update is done.

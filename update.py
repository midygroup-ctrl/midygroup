#!/usr/bin/env python3
# Updater for nyujoohaen.com. Runs on the web server, started every five minutes by systemd (nyujoohaen-updater.timer).
# It asks the branch "nyujoohaen-update" of the owner's repository github.com/midygroup-ctrl/midygroup whether there is a new update that the owner has confirmed.
# If so: check it, keep a copy of the old files, replace the files of the website, check the website, otherwise put the old files back.
# What it can do is fixed in this file. From GitHub it takes only data (pages, page programs, pictures and lists), never commands or programs for the server.
# It writes only into the web folder of nyujoohaen.com and into its own folder /var/lib/nyujoohaen-updater. The folder admin/ of the website is never touched.
#   update.py find          names the web folder (reads the settings of nginx)      update.py run          looks for an update and puts it in place
import fcntl, hashlib, http.client, io, json, lzma, os, re, secrets, shutil, socket, ssl, stat, sys, time, urllib.parse, urllib.request, zipfile

BASE = os.environ.get('NU_BASE', 'https://raw.githubusercontent.com/midygroup-ctrl/midygroup/nyujoohaen-update')
SITE = os.environ.get('NU_SITE', 'https://nyujoohaen.com')
HOME = os.environ.get('NU_HOME', '/var/lib/nyujoohaen-updater')
CONF = os.environ.get('NU_CONF', '/etc/nginx')
PLACES = os.environ.get('NU_PLACES', '/var/www:/srv:/usr/share/nginx').split(':')
PATIENCE = int(os.environ.get('NU_PATIENCE', '90'))      # seconds: how long the website may take to show the new files
MARK = ('index.html', 'tours.html', 'assets/mobile3.js', 'assets/css/mobile.css')      # the web folder is recognised by these files
MAIN = ('', 'tw/', 'ko/', 'en/', 'tours.html', 'partner.html', 'privacy.html', 'terms.html', 'news/route.html', 'news/service.html', 'news/digital.html', 'ko/tours.html', 'en/tours.html', 'tw/tours.html', 'sitemap.xml', 'robots.txt')
NAME = re.compile(r'[A-Za-z0-9_-][A-Za-z0-9_.-]*(?:/[A-Za-z0-9_-][A-Za-z0-9_.-]*)*')      # no part may begin with a dot: no .htaccess, no ..
KIND = {'html', 'js', 'mjs', 'css', 'json', 'txt', 'xml', 'svg', 'webp', 'png', 'jpg', 'jpeg', 'gif', 'ico', 'pdf', 'webmanifest', 'woff', 'woff2', 'mp3', 'mp4'}
STEP = re.compile(r'[a-z0-9][a-z0-9-]{0,40}'); PACK = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,80}\.zip'); HEX = re.compile(r'[0-9a-f]{64}')
sha = lambda b: hashlib.sha256(b).hexdigest()


class Stop(Exception):
    """The update is not put in place (or was taken back). The text goes into the public status file: no paths of the server in it."""


class Later(Exception):
    """Nothing was done and nothing is wrong with the update: the next run tries again."""


def say(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


# ---------- reading
def download(name, limit):
    for n in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(f'{BASE}/{name}', headers={'User-Agent': 'website-updater'}), timeout=60) as r: b = r.read(limit + 1)
            if len(b) > limit: raise Stop(f'{name} is larger than allowed')
            return b
        except OSError as e: err = e; time.sleep(3 * (n + 1))
    raise OSError(f'{name}: {err}')


ways = [urllib.parse.urlsplit(SITE).hostname, '127.0.0.1']


def site(path):
    """What visitors get. Some servers cannot call their own public address: then the same name is asked for on the machine itself. The way that works is tried first next time."""
    u = urllib.parse.urlsplit(SITE); tls = u.scheme == 'https'; port = u.port or (443 if tls else 80); err = None
    for addr in list(ways):
        try:
            s = socket.create_connection((addr, port), 10); s.settimeout(30)
            if tls: s = ssl.create_default_context().wrap_socket(s, server_hostname=u.hostname)
            c = http.client.HTTPConnection(u.hostname, port, timeout=30); c.sock = s
            c.request('GET', '/' + path, headers={'Host': u.netloc, 'Accept-Encoding': 'identity', 'Cache-Control': 'no-cache', 'User-Agent': 'website-updater'}); r = c.getresponse(); b = r.read(); c.close()
            ways.remove(addr); ways.insert(0, addr); return r.status, b
        except (OSError, http.client.HTTPException) as e: err = e
    raise OSError(f'the website does not answer: {type(err).__name__} {err}')


def read(p):
    with open(p, 'rb') as f: return f.read()


# ---------- the web folder
def settings():
    """The texts of the settings of nginx, those that name this website first."""
    host = urllib.parse.urlsplit(SITE).hostname; texts = []
    for dp, dn, fs in os.walk(CONF, followlinks=True):
        dn[:] = sorted(d for d in dn if not d.startswith('modules'))
        for f in sorted(fs):
            f = os.path.join(dp, f)
            try:
                if os.path.getsize(f) < 1_000_000: texts.append(re.sub(r'(?m)#.*$', '', read(f).decode('utf8', 'replace')))
            except OSError: pass
    return sorted(texts, key=lambda t: host not in t)


def folders():
    """Folders that nginx names, then the usual places down to the third level."""
    r = [x.strip() for t in settings() for x in re.findall(r'(?:^|[;{}\s])(?:root|alias)\s+["\']?([^"\';]+?)["\']?\s*;', t)]
    for top in PLACES:
        for dp, dn, fs in os.walk(top):
            if 'index.html' in fs: r.append(dp)
            dn[:] = sorted(d for d in dn if not d.startswith('.')) if dp[len(top):].count('/') < 3 else []
    return list(dict.fromkeys(os.path.realpath(x) for x in r if x.startswith('/') and '$' not in x))


def shown(root):
    """A small file with a random word is put into the folder and asked for by the public address. Only the folder that visitors see passes. The file is taken away again."""
    word = secrets.token_hex(16); f = f'{root}/update-check-{word[:8]}.txt'
    try:
        with open(f, 'x') as h: h.write(word)
        os.chmod(f, 0o644); return site(os.path.basename(f)) == (200, word.encode())
    except OSError: return False
    finally:
        if os.path.exists(f): os.unlink(f)


def find():
    """The folder whose files are exactly what visitors of nyujoohaen.com get."""
    want = {}
    for f in MARK:
        st, b = site(f)
        if st != 200: raise SystemExit(f'the website does not answer as expected: /{f} ({st})')
        want[f] = b
    for r in folders():
        if len(r) > 4 and all(os.path.isfile(f'{r}/{f}') and read(f'{r}/{f}') == b for f, b in want.items()) and shown(r): return r
    return ''


class Web:
    def __init__(self, root):
        self.root = os.path.realpath(root)
        if len(self.root) < 5 or not all(os.path.isfile(f'{self.root}/{f}') for f in MARK): raise Stop('the web folder is not the expected one')
        self.like = os.stat(f'{self.root}/index.html')

    def path(self, p):
        """Address of a file of the site. Never outside the web folder, never through a link."""
        t = os.path.join(self.root, p); d = os.path.dirname(t)
        while not os.path.lexists(d): d = os.path.dirname(d)
        if os.path.realpath(d) != d or os.path.islink(t) or os.path.isdir(t) or not (d + '/').startswith(self.root + '/'): raise Stop(f'{p}: not a plain file of the website')
        return t

    def sha(self, p):
        t = self.path(p); return sha(read(t)) if os.path.isfile(t) else None

    def folder(self, d):
        if os.path.isdir(d): return
        self.folder(os.path.dirname(d)); st = os.stat(self.root); os.mkdir(d); os.chmod(d, stat.S_IMODE(st.st_mode))
        if (st.st_uid, st.st_gid) != (os.geteuid(), os.getegid()): os.chown(d, st.st_uid, st.st_gid)

    def put(self, p, b, like=None):
        """New content under a temporary name, owner and rights like the file it replaces, then renamed in one step."""
        t = self.path(p); self.folder(os.path.dirname(t)); st = like or (os.stat(t) if os.path.exists(t) else self.like); tmp = f'{os.path.dirname(t)}/.new.update.{os.path.basename(t)}'
        if os.path.lexists(tmp): os.unlink(tmp)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(fd, 'wb') as f:
                f.write(b); f.flush(); os.fchmod(f.fileno(), stat.S_IMODE(st.st_mode) & 0o777)
                me = os.fstat(f.fileno())
                if (me.st_uid, me.st_gid) != (st.st_uid, st.st_gid): os.fchown(f.fileno(), st.st_uid, st.st_gid)
                os.fsync(f.fileno())
            os.replace(tmp, t)
        except BaseException:
            if os.path.lexists(tmp): os.unlink(tmp)
            raise

    def remove(self, p):
        t = self.path(p)
        if os.path.isfile(t): os.unlink(t)


# ---------- an update package: lists and changed pieces, nothing that is run on the server
class Package:
    def __init__(self, data):
        try:
            self.z = zipfile.ZipFile(io.BytesIO(data)); text = lambda n: self.z.read(n).decode('utf8').split('\n')
            pairs = lambda n: {l[66:]: l[:64] for l in text(n) if l}
            self.old, self.new, self.order, self.added = pairs('old.sha256'), pairs('new.sha256'), [l for l in text('order.txt') if l], {l for l in text('added.txt') if l}
            d = lzma.LZMADecompressor(); raw = d.decompress(self.z.read('changes.json.xz'), max_length=400_000_000)
            if not d.eof: raise ValueError('too large')
            self.changes = json.loads(raw)
        except (KeyError, ValueError, zipfile.BadZipFile, lzma.LZMAError, UnicodeDecodeError) as e: raise Stop(f'the package cannot be read ({type(e).__name__})')
        for p in self.new:
            if not NAME.fullmatch(p) or len(p) > 200 or p.rsplit('.', 1)[-1].lower() not in KIND or p.split('/')[0].lower() == 'admin': raise Stop('a file in the package is not allowed: ' + re.sub(r'[^\w./-]', '?', p)[:80])
        if not self.new or sorted(self.order) != sorted(self.new) or set(self.changes) != set(self.new) or self.added & set(self.old) or self.added | set(self.old) != set(self.new): raise Stop('the lists of the package do not fit together')
        if not all(HEX.fullmatch(h) for h in (*self.old.values(), *self.new.values())): raise Stop('the lists of the package are not in order')

    def make(self, p, now):
        """The new content of a file, from its present content and the changed pieces."""
        x = self.changes[p]
        if 'raw' in x: b = self.z.read('raw/' + p)
        elif 'new' in x: b = x['new'].encode('utf8')
        else:
            a = now.decode('utf8'); at = 0; r = []
            for s, n, t in x['ops']: r += [a[at:at + s], t]; at += s + n
            b = ''.join([*r, a[at:]]).encode('utf8')
        if sha(b) != self.new[p]: raise Stop(f'{p}: the result is not the expected one')
        return b


# ---------- memory of what has been done, and the public status file
def state(): return json.loads(read(HOME + '/state.json')) if os.path.exists(HOME + '/state.json') else {'done': [], 'stopped': {}, 'log': []}


def save(s):
    with open(HOME + '/state.new', 'w') as f: json.dump(s, f, indent=1); f.flush(); os.fsync(f.fileno())
    os.replace(HOME + '/state.new', HOME + '/state.json')


def note(web, s, text):
    say(text); s['log'] = (s['log'] + [time.strftime('%Y-%m-%d %H:%M UTC  ', time.gmtime()) + text])[-12:]; save(s)
    web.put('update-status.txt', ('\n'.join(['nyujoohaen.com updates', *s['log']]) + '\n').encode())


# ---------- putting an update in place, and taking it back
def pages(web, files=()):
    """Do visitors get the website? The most important pages answer, and each replaced file arrives as it lies in the folder. Asked again until PATIENCE is over."""
    end = time.time() + PATIENCE
    while True:
        bad = []
        for p in dict.fromkeys((*MAIN, *files)):
            try: st, b = site(urllib.parse.quote(p))
            except OSError: st, b = 0, b''
            if st != 200 or p in files and sha(b) != web.sha(p): bad.append(f'/{p} ({st})')
            if len(bad) > 2: break
        if not bad or time.time() > end: return bad
        time.sleep(3)


def back(web, bak, lists):
    """The old files of one update back in place, the pages first. The files that it had added are removed."""
    for p in reversed(lists['order']):
        if p in lists['old'] and web.sha(p) != lists['old'][p]:
            f = f'{bak}/files/{p}'; b = read(f)
            if sha(b) != lists['old'][p]: raise Stop(f'the copy of {p} is damaged')
            web.put(p, b, os.stat(f))
    for p in lists['added']: web.remove(p)


def apply(web, step, data):
    pk = Package(data); stage, bak = HOME + '/stage', f'{HOME}/backup/{step}'; now = {p: web.sha(p) for p in pk.order}
    odd = [p for p in pk.order if now[p] != pk.new[p] and now[p] != pk.old.get(p)]
    if odd: raise Stop(f'{len(odd)} files of the website are not the ones this update was made for, nothing was changed: ' + ', '.join(odd[:5]))
    packed = [p + e for p in pk.order for e in ('.gz', '.br') if os.path.exists(web.path(p) + e)]
    if packed: raise Stop('there are packed copies beside the files, nothing was changed: ' + ', '.join(packed[:5]))
    before = pages(web)
    if before: raise Later('the website does not answer as it should, nothing was changed: ' + ', '.join(before))
    todo = [p for p in pk.order if now[p] != pk.new[p]]; say(f'{step}: {len(pk.new)} files, {len(todo)} to replace')
    size = sum(os.path.getsize(web.path(p)) for p in todo if now[p]); free = min(shutil.disk_usage(d).free for d in (HOME, web.root))
    if free < 3 * size + len(data) * 40 + 100_000_000: raise Stop('too little space on the disk, nothing was changed')
    lists = dict(old=pk.old, new=pk.new, order=pk.order, added=sorted(pk.added)); shutil.rmtree(stage, ignore_errors=True); os.makedirs(bak + '/files', exist_ok=True)
    if os.path.exists(bak + '/lists.json') and json.loads(read(bak + '/lists.json')) != lists: raise Stop(f'there is a copy of another update with the name {step}, nothing was changed')
    # first everything beside the website: the copies of the old files and the new files, both checked
    for p in todo:
        b = read(web.path(p)) if now[p] else None; n = pk.make(p, b)
        if b is not None:
            f = f'{bak}/files/{p}'; os.makedirs(os.path.dirname(f), exist_ok=True); st = os.stat(web.path(p))
            with open(f, 'wb') as h: h.write(b); os.fchmod(h.fileno(), stat.S_IMODE(st.st_mode) & 0o777); os.fchown(h.fileno(), st.st_uid, st.st_gid)
        os.makedirs(os.path.dirname(f'{stage}/{p}'), exist_ok=True)
        with open(f'{stage}/{p}', 'wb') as h: h.write(n)
    with open(bak + '/lists.new', 'w') as h: json.dump(lists, h)
    os.replace(bak + '/lists.new', bak + '/lists.json'); say('copies of the old files made, new files ready')
    try:
        for p in todo: web.put(p, read(f'{stage}/{p}'))
        wrong = [p for p in pk.order if web.sha(p) != pk.new[p]]
        if wrong: raise Stop(f'{len(wrong)} files were not replaced')
        bad = pages(web, pk.order)
        if bad: raise Stop('these pages do not answer as they should: ' + ', '.join(bad[:5]))
    except (Stop, OSError) as e:
        say('taking everything back:', e); back(web, bak, lists); left = [p for p in pk.old if web.sha(p) != pk.old[p]]
        raise Stop((str(e) if isinstance(e, Stop) else type(e).__name__) + ('. The old files are in place again' if not left else f'. CAREFUL: {len(left)} old files could not be put back'))
    finally: shutil.rmtree(stage, ignore_errors=True)
    return f'{step}: in place, {len(todo)} files replaced'


def undo(web, s, step):
    bak = f'{HOME}/backup/{step}'
    if not s['done'] or s['done'][-1]['step'] != step: raise Stop(f'{step} is not the last update, nothing was changed')
    lists = json.loads(read(bak + '/lists.json')); odd = [p for p in lists['order'] if web.sha(p) not in (lists['new'][p], lists['old'].get(p))]
    if odd: raise Stop(f'{len(odd)} files were changed since, nothing was put back: ' + ', '.join(odd[:5]))
    back(web, bak, lists); bad = pages(web, list(lists['old'])); s['done'].pop(); shutil.rmtree(bak, ignore_errors=True)
    return f'{step}: taken back, the old files are in place' + (', but these pages do not answer: ' + ', '.join(bad) if bad else '')


def run():
    lock = open(HOME + '/lock', 'w')
    try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError: say('another run is still working'); return 0
    try: web = Web(read(HOME + '/web.txt').decode().strip())
    except (Stop, OSError) as e: say('the web folder is not the expected one:', e); return 1
    s = state()
    try: rel = json.loads(download('release.json', 100_000)); steps = rel['steps']; assert isinstance(steps, list) and len(steps) < 200
    except OSError as e: say('GitHub does not answer:', e); return 0
    except (Stop, ValueError, KeyError, TypeError, AssertionError): say('the list of updates cannot be read'); return 1
    for x in steps:
        name, file, want, un = x.get('step', ''), x.get('file', ''), x.get('sha256', ''), x.get('undo', '')
        key = 'undo ' + name if un else want
        if not STEP.fullmatch(name) or un and not STEP.fullmatch(un) or not un and not (PACK.fullmatch(file) and HEX.fullmatch(want)): say('an entry of the list of updates is not in order'); return 1
        if key in [d['key'] for d in s['done']] or key in s.get('undone', []): continue
        if key in s['stopped']: say(f'{name} was stopped before: {s["stopped"][key]}'); return 1
        try:
            if un: text = undo(web, s, un); s.setdefault('undone', []).append(key); s['undone'] += [y['sha256'] for y in steps if y.get('step') == un and y.get('sha256')]
            else:
                data = download(file, 100_000_000)
                if sha(data) != want: say(f'{file}: the fingerprint does not fit yet, trying again later'); return 0      # GitHub may still deliver an older file for some minutes
                text = apply(web, name, data); s['done'].append(dict(step=name, key=key, time=int(time.time())))
                for d in s['done'][:-12]: shutil.rmtree(f"{HOME}/backup/{d['step']}", ignore_errors=True)      # copies of the last twelve updates are enough
        except Later as e: say(f'{name}: {e}. Trying again later'); return 0
        except Stop as e: s['stopped'][key] = str(e); note(web, s, f'STOP {name}: {e}'); return 1
        except OSError as e:      # disk, rights, connection: twice more by itself, then it waits for a new package
            s.setdefault('tries', {}); s['tries'][key] = s['tries'].get(key, 0) + 1; save(s); say(f'{name}: {e}')
            if s['tries'][key] > 2: s['stopped'][key] = type(e).__name__; note(web, s, f'STOP {name}: {type(e).__name__}')
            return 1
        note(web, s, text)
    say('everything is up to date'); return 0


if __name__ == '__main__':
    os.umask(0o022)
    if sys.argv[1:] == ['find']:
        try: r = find()
        except OSError as e: sys.exit(str(e))
        if r: print(r)
        else:      # what one needs to know to see why: only these three kinds of lines, no others
            for l in dict.fromkeys(' '.join(x.split())[:160] for t in settings() for x in re.findall(r'(?:^|[;{}\s])((?:server_name|root|alias|proxy_pass)\s+[^;{}]+);', t)): print('nginx:', l, file=sys.stderr)
            sys.exit(1)
    elif sys.argv[1:] == ['run']: sys.exit(run())
    else: sys.exit('update.py find | run')

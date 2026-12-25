#!/usr/bin/env python3
# Settings of the web server for jejuhow.com (item 24). Run once on the server:
#   python3 server.py            puts the settings in, asks the live website, and takes everything back by itself if one answer is wrong
#   python3 server.py remove     takes the settings away again
# What it changes: one new file /etc/apache2/jejuhow-server/jejuhow.conf and ONE line inside the site block of jejuhow.com that reads it. If the server
# can do it (HTTP/2), also the link /etc/apache2/mods-enabled/http2.load; the newer transfer itself is switched on only inside the block of jejuhow.com.
# No other site block, no general setting and no file of a website is touched. Copies of the old settings: /var/lib/jejuhow-server/copies.
import fcntl, glob, hashlib, http.client, io, json, os, re, shutil, signal, socket, ssl, subprocess, sys, time

NAME, OTHER = 'jejuhow.com', 'njh-dmc.com'
A, OWN, HOME, PROG = '/etc/apache2', '/etc/apache2/jejuhow-server/jejuhow.conf', '/var/lib/jejuhow-server', '/opt/jejuhow-server/server.py'
UPD, UPROG = '/var/lib/jejuhow-updater', '/opt/jejuhow-updater/update.py'
H2MARK = f'{HOME}/h2-by-us'      # there if the link http2.load is ours
LINE = f'    IncludeOptional {OWN}\n'; H2LINK, H2FILE = f'{A}/mods-enabled/http2.load', f'{A}/mods-available/http2.load'
H2 = '''
# 7. Newer transfer (HTTP/2): many files at the same time over one connection
<IfModule mod_http2.c>
    Protocols h2 http/1.1
    H2Upgrade off
</IfModule>
'''
SETTINGS = r'''# Settings of jejuhow.com only (item 24). This file is read inside the site block of jejuhow.com and nowhere else.
# Written by /opt/jejuhow-server/server.py. Take it back:  sudo python3 -I /opt/jejuhow-server/server.py remove

# 1. A file that has not changed is not sent again (before this, packed files were always sent again in full)
<IfModule mod_deflate.c>
    DeflateAlterETag NoChange
</IfModule>

# 2. How long a browser keeps files. Pages: ask every time. Programs, styles: 10 minutes, for one more day the kept file is
#    shown while the new one is fetched. Lists: 10 minutes. Pictures: 1 day, then the same for a week.
<IfModule mod_headers.c>
    <FilesMatch "\.(html|webmanifest)$">
        Header set Cache-Control "no-cache"
    </FilesMatch>
    <FilesMatch "\.(js|mjs|css)$">
        Header set Cache-Control "max-age=600, stale-while-revalidate=86400"
    </FilesMatch>
    <FilesMatch "\.json$">
        Header set Cache-Control "max-age=600"
    </FilesMatch>
    <FilesMatch "\.(webp|png|jpe?g|gif|svg|ico|woff2?)$">
        Header set Cache-Control "max-age=86400, stale-while-revalidate=604800"
    </FilesMatch>
    <FilesMatch "\.pdf$">
        Header set Cache-Control "max-age=86400"
    </FilesMatch>
    # the offline program, the live weather and the note of the updater are never kept without asking
    <FilesMatch "^(sw\.js|island\.json|update-status\.txt)$">
        Header set Cache-Control "no-cache"
    </FilesMatch>
</IfModule>

# Everything below leaves the member service (/api/) alone
<LocationMatch "^/(?!api(/|$))">
    # 3. Wrong address: the page of the site, in five languages
    ErrorDocument 404 /404.html

    # 4. /read-seongsan leads to /read-seongsan.html, if there is such a page
    <IfModule mod_alias.c>
        <If "%{REQUEST_URI} =~ m#^/[A-Za-z0-9/_-]*[A-Za-z0-9_-]$# && -f '%{DOCUMENT_ROOT}%{REQUEST_URI}.html'">
            RedirectMatch 301 "^(/.+)$" "$1.html"
        </If>
    </IfModule>

    # 5. Text files name their character set; lists and drawings travel packed
    AddCharset utf-8 .txt .md
    <IfModule mod_deflate.c>
        <IfModule mod_filter.c>
            AddOutputFilterByType DEFLATE text/html text/plain text/xml text/css text/javascript application/javascript application/xml application/json image/svg+xml application/manifest+json
        </IfModule>
    </IfModule>

    # 6. Basic safety
    <IfModule mod_headers.c>
        Header always set X-Content-Type-Options "nosniff"
        Header always set X-Frame-Options "SAMEORIGIN"
        Header always set Referrer-Policy "strict-origin-when-cross-origin"
        Header always set Strict-Transport-Security "max-age=86400" "expr=%{HTTPS} == 'on'"
    </IfModule>
</LocationMatch>
'''
LOG = []


class Stop(Exception):
    """Nothing is changed, or everything is taken back. Text: English, Chinese."""


def say(*a):
    t = ' '.join(str(x) for x in a); LOG.append(t)
    try: sys.stdout.buffer.write((t + '\n').encode('utf8')); sys.stdout.buffer.flush()
    except OSError: pass      # the window was closed: go on and finish


def box(*lines):
    say(); say('#' * 60)
    for l in lines: say('#  ' + l)
    say('#' * 60)


def run(*c, t=90):
    try: r = subprocess.run(c, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=t, start_new_session=True); return r.returncode, r.stdout.decode('utf8', 'replace')
    except (OSError, subprocess.TimeoutExpired) as e: return 99, type(e).__name__


def read(p):
    with open(p, 'rb') as f: return f.read()


def write(p, b, like=None):
    """New content under a temporary name, then renamed in one step; owner and rights stay as they were."""
    st = os.stat(like or p) if os.path.exists(like or p) else None; tmp = os.path.join(os.path.dirname(p), f'.{os.path.basename(p)}.jejuhow-new')
    try:
        with open(tmp, 'wb') as f:
            f.write(b); f.flush(); os.fchmod(f.fileno(), st.st_mode & 0o777 if st else 0o644)
            if st: os.fchown(f.fileno(), st.st_uid, st.st_gid)
            os.fsync(f.fileno())
        os.replace(tmp, p)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


def put_back(p, b):
    """The way back must also work on a full disk: then the old content is written over the new one (it is shorter and needs no new space)."""
    try: write(p, b)
    except OSError:
        with open(p, 'r+b') as f: f.write(b); f.truncate(); f.flush(); os.fsync(f.fileno())


# ---------- asking the websites, as a visitor does
DEAD = set()      # public addresses that cannot be called from here: not tried again and again


def ask(host, path='/', tls=True, gzip=True, **head):
    """status, headers (without the time), content, kind of connection. The public address first; some servers cannot call it: then the machine itself."""
    err = 'no answer'; port = 443 if tls else 80
    for addr in (host, '127.0.0.1'):
        if (addr, port) in DEAD: continue
        try: s = socket.create_connection((addr, port), 10); s.settimeout(30)
        except OSError as e: err = type(e).__name__; DEAD.update({(addr, port)} if addr == host else ()); continue
        try:
            if tls: s = ssl.create_default_context().wrap_socket(s, server_hostname=host)
            c = http.client.HTTPConnection(host, 443 if tls else 80); c.sock = s
            c.request('GET', path, headers={'Host': host, 'Accept-Encoding': 'gzip' if gzip else 'identity', 'User-Agent': 'jejuhow-server', **{k.replace('_', '-'): v for k, v in head.items()}})
            r = c.getresponse(); b = r.read(); h = [(k, v) for k, v in r.getheaders() if k.lower() not in ('date', 'age')]; c.close(); return r.status, h, b
        except (OSError, http.client.HTTPException, ValueError) as e: err = type(e).__name__
    return 0, [], err.encode()


def kind(host):
    """Which transfer a new browser gets: h2 or http/1.1."""
    for addr in (host, '127.0.0.1'):
        if (addr, 443) in DEAD: continue
        try:
            x = ssl.create_default_context(); x.set_alpn_protocols(['h2', 'http/1.1'])
            with x.wrap_socket(socket.create_connection((addr, 443), 10), server_hostname=host) as s: return s.selected_alpn_protocol() or 'http/1.1', [v for k, v in s.getpeercert().get('subjectAltName', ())]
        except OSError: pass
    return 'none', []


def one(headers, name): return [v for k, v in headers if k.lower() == name.lower()]


def others(names):
    """How every other website of this server answers: status, all headers, content. Compared before and after."""
    r = {}
    for h in names:
        for tls in (True, False):
            for p in ('/', '/index.html', '/robots.txt', '/no-such-page-7431', '/api/member'):
                for gz in (True, False):
                    if gz or p == '/': r[h, tls, p, gz] = ask(h, p, tls, gz)
        b = r[h, True, '/', False]
        for p in dict.fromkeys(re.findall(rb'(?:src|href)="/?([\w./-]+\.(?:css|js|svg|png|jpe?g|webp|json))["?]', b[2])[:12] if b[0] == 200 else []):
            p = '/' + p.decode(); r[h, True, p, True] = a = ask(h, p); mark = one(a[1], 'etag')
            if mark: r[h, True, p, 'again'] = ask(h, p, If_None_Match=mark[0])
        r[h, 'transfer'] = kind(h)
    return r


def same(before, twice, after):
    """What was the same twice before must be the same now. Returns the addresses that differ."""
    bad = []
    for k, a in before.items():
        b, c = twice.get(k), after.get(k)
        if a == b and a != c or c is None or a[0] == (b or a)[0] != c[0]: bad.append(' '.join(str(x) for x in k if not isinstance(x, bool)))
    return bad


# ---------- the settings of Apache
def blocks():
    """The site blocks as Apache itself understands them: port -> groups of (names, file, line), in the order in which Apache looks."""
    code, t = run('apache2ctl', '-t', '-D', 'DUMP_VHOSTS')
    if code: raise Stop('the settings of the web server cannot be read', '读不到服务器的设置')
    ports, group = {}, None
    for l in t.split('\n'):
        if m := re.match(r'^(\S+):(\d+|\*)\s+is a NameVirtualHost', l): group = []; ports.setdefault(m[2], []).append((m[1], group))
        elif m := re.match(r'^\s+port (\d+|\*) namevhost (\S+) \((.+):(\d+)\)', l): group.append(block(m[3], int(m[4]), m[2]))
        elif m := re.match(r'^(\S+):(\d+|\*)\s+(\S+) \((.+):(\d+)\)', l): ports.setdefault(m[2], []).append((m[1], [block(m[4], int(m[5]), m[3])]))
    return ports


def block(file, line, shown):
    real = os.path.realpath(file); L = read(real).decode('latin-1').splitlines(True); i = line - 1
    if i >= len(L) or not re.match(r'\s*<VirtualHost\b', L[i], re.I): return dict(file=real, start=i, end=None, named=[shown.lower()], names=[shown.lower()], root='')
    n = next((k for k in range(i, len(L)) if re.match(r'\s*</VirtualHost>', L[k], re.I)), None); t = ''.join(L[i:n]); names = []
    for m in re.finditer(r'(?im)^\s*Server(?:Name|Alias)\s+(.+?)\s*$', t): names += [re.sub(r'^https?://|:\d+$', '', x.strip('"\'')).lower() for x in m[1].split()]
    m = re.search(r'(?im)^\s*DocumentRoot\s+"?([^"\n]*?)"?\s*$', t)
    return dict(file=real, start=i, end=n, named=names, names=names or [shown.lower()], root=os.path.realpath(m[1]) if m else '')


def fits(name, pattern): return re.fullmatch(re.escape(pattern).replace(r'\*', '.*').replace(r'\?', '.'), name) is not None


def serving(ports, name, port):
    """The block that answers for this name: the first one that carries the name, otherwise the first of its group."""
    found = [(next((b for b in g if any(fits(name, n) for n in b['names'])), g[0]), any(fits(name, n) for b in g for n in b['names'])) for p in (port, '*') for _, g in ports.get(p, [])]
    named = [b for b, by in found if by]; r = named or [b for b, _ in found]; keys = {(b['file'], b['start']) for b in r}
    if len(keys) > 1: raise Stop(f'{name} has more than one site block for port {port}', f'{name} 在 {port} 端口有好几段设置，程序不能替您选')
    return (r[0], bool(named)) if r else (None, False)


def choose():
    ports = blocks(); port = '443' if ports.get('443') else '80'; b, named = serving(ports, NAME, port); web = read(UPD + '/web.txt').decode().strip() if os.path.exists(UPD + '/web.txt') else ''
    no = lambda en, zh: Stop(en, zh)
    if not b or b['end'] is None: raise no(f'the site block of {NAME} was not found', f'没有找到 {NAME} 的那一段设置')
    if any(not (n == NAME or n.endswith('.' + NAME)) for n in b['named']): raise no(f'the site block of {NAME} also serves another name ({", ".join(b["named"][:5])})', f'{NAME} 和别的网站共用一段设置，改了会影响别的网站')
    if web and b['root'] and b['root'] != os.path.realpath(web) or not named and (not web or b['root'] != os.path.realpath(web)): raise no(f'the site block for {NAME} belongs to another folder ({b["root"] or "?"})', f'找到的那一段设置不是 {NAME} 的网站文件夹')
    for n in (OTHER, 'www.' + OTHER):
        for p in ('443', '80'):
            try: o, _ = serving(ports, n, p)
            except Stop: continue
            if o and (o['file'], o['start']) == (b['file'], b['start']): raise no(f'{n} is answered by the same site block', f'{n} 和 {NAME} 用的是同一段设置，改了会影响它')
    return b, port, neighbours(ports)


def neighbours(ports):
    """The names of all other websites on this server."""
    more = sorted({n for g in ports.values() for _, x in g for y in x for n in y['named'] if '.' in n and '*' not in n and n != NAME and not n.endswith('.' + NAME)} - {OTHER, 'www.' + OTHER})
    return [OTHER, 'www.' + OTHER] + more[:10]


def shape(ports):
    """The site blocks without their line numbers: must be the same before and after."""
    return {p: [(a, [(b['file'], b['names'], b['root']) for b in g]) for a, g in x] for p, x in ports.items()}


def modules():
    code, t = run('apache2ctl', '-M')
    if code: raise Stop('the modules of the web server cannot be read', '读不到服务器的模块表')
    return set(re.findall(r'(?m)^\s*(\w+)_module\b', t))


def tested():
    code, t = run('apache2ctl', 'configtest'); return code == 0, ' / '.join(l for l in t.split('\n') if l.strip() and 'AH00558' not in l and 'AH00557' not in l)[-400:]


def reload():
    code, t = run('systemctl', 'reload', 'apache2'); time.sleep(2); return code == 0 and run('systemctl', 'is-active', 'apache2')[0] == 0


def tidy():
    if os.path.isdir(os.path.dirname(OWN)) and not os.listdir(os.path.dirname(OWN)): os.rmdir(os.path.dirname(OWN))


class Keep:
    """The settings as they are now, in memory and on the disk, and the way back."""
    def __init__(self, file):
        self.old = {p: read(p) if os.path.isfile(p) else None for p in (file, OWN)}; self.link = os.path.lexists(H2LINK); self.home = ask(NAME, '/', TLS[0])[:2]; d = f'{HOME}/copies/{time.strftime("%Y%m%d-%H%M%S")}'; os.makedirs(d, mode=0o700, exist_ok=True); self.dir = d
        with open(d + '/where.txt', 'w') as f: f.write(f'{file}\n')
        shutil.copy2(file, d)

    def back(self):
        for p, b in sorted(self.old.items(), key=lambda x: x[1] is not None):      # first what did not exist: without our own file the line in the block does nothing
            if b is None and os.path.isfile(p): os.unlink(p)
            elif b is not None and (not os.path.isfile(p) or read(p) != b): put_back(p, b)
        if not self.link:
            for p in (H2LINK, H2MARK):
                if os.path.lexists(p): os.unlink(p)
        tidy(); good = tested()[0]; reload()
        if run('systemctl', 'is-active', 'apache2')[0]: run('systemctl', 'restart', 'apache2'); time.sleep(3)
        return good and all((read(p) if os.path.isfile(p) else None) == b for p, b in self.old.items()) and ask(NAME, '/', TLS[0])[:2] == self.home


TLS = [True]


def place(file, start, h2, link):
    """Our own file, and the one line inside the block. The line of an earlier run is taken out first."""
    L = [l for l in read(file).decode('latin-1').splitlines(True) if OWN not in l]; at = [i for i, l in enumerate(L) if re.match(r'\s*<VirtualHost\b', l, re.I)]
    now = read(file).decode('latin-1').splitlines(True); nth = sum(1 for l in now[:start] if re.match(r'\s*<VirtualHost\b', l, re.I)); i = at[nth]
    end = next(k for k in range(i, len(L)) if re.match(r'\s*</VirtualHost>', L[k], re.I)); L.insert(end, LINE if not L[end].endswith('\r\n') else LINE[:-1] + '\r\n')
    os.makedirs(os.path.dirname(OWN), mode=0o755, exist_ok=True); write(OWN, (SETTINGS + (H2 if h2 else '')).encode('utf8')); write(file, ''.join(L).encode('latin-1'))
    if h2 and link and not os.path.lexists(H2LINK): write(H2MARK, b''); os.symlink('../mods-available/http2.load', H2LINK)      # the mark first: "take back" then knows our link even after a cut-off run


# ---------- is every answer right?
def member(): return {p: ask(NAME, p, TLS[0], gz) for p, gz in (('/api/member', True), ('/api/no-such-service-7431', False))}


def lead(): return {(h, tls): (r[0], one(r[1], 'location')) for h, tls in ((NAME, False), ('www.' + NAME, True), ('www.' + NAME, False)) if TLS[0] or not tls for r in [ask(h, '/', tls)]}


def look(root, mods, version, before):
    """The questions to the live website. Returns the wrong answers."""
    bad = []; head, pack = 'headers' in mods, {'deflate', 'filter'} <= mods; T = TLS[0]
    def rule(ok, en, zh):
        rows.append((bool(ok), en, zh))
        if not ok: bad.append(en)
    rows = []; cc = lambda r: one(r[1], 'cache-control'); g = lambda p, **k: ask(NAME, p, T, **k); disk = lambda p: read(f'{root}/{p}') if os.path.isfile(f'{root}/{p}') else None
    pages = {p: g(p, gzip=False) for p in ('/', '/zh-hant/', '/en/', '/ko/', '/ja/')}
    rule(all(r[0] == 200 and r[2] == disk(p[1:] + 'index.html') for p, r in pages.items()), 'home page, five languages', '首页，五种语言')
    page = disk('404.html'); wrong = [g(p + 'no-such-page-7431', gzip=False) for p in pages]
    rule(page and all(r[0] == 404 and r[2] == page for r in wrong), 'wrong address, five languages: own page', '网址打错，五种语言：本站自己的提示页')
    js = first(root, '.js'); files = [p for p in ('/', '/sw.js', '/' + js if js else '', '/assets/route-atlas/places.json', '/favicon.ico') if p == '/' or p and disk(p[1:]) is not None]
    if version >= (2, 4, 58) or not pack:
        again = [(p, g(p, If_None_Match=(one(g(p)[1], 'etag') or ['none'])[0])) for p in files]
        rule(all(r[0] == 304 and not r[2] for p, r in again), f'unchanged files are not sent again ({len(files)} files)', f'没改过的文件不再整份重发（{len(files)} 个文件）')
    if pack: rule(all(one(g(p)[1], 'content-encoding') == ['gzip'] for p in files if p != '/favicon.ico'), 'texts, programs and lists are packed', '网页、程序、数据压缩后再发')
    if head:
        safe = {'x-content-type-options': 'nosniff', 'x-frame-options': 'SAMEORIGIN', 'referrer-policy': 'strict-origin-when-cross-origin', **({'strict-transport-security': 'max-age=86400'} if T else {})}
        rule(all(one(r[1], k) == [v] for r in (pages['/'], wrong[0], g('/sw.js')) for k, v in safe.items()), 'basic safety headers', '基本的安全设置')
        rule(cc(pages['/']) == ['no-cache'] and (not js or cc(g('/' + js)) == ['max-age=600, stale-while-revalidate=86400']), 'pages are asked for every time, programs are kept', '网页每次都问有没有新版，程序先留着用')
        rule(cc(g('/sw.js')) == ['no-cache'], 'the offline program is never kept long', '离线程序不会留旧的')
    name = next((p for p in ('read-seongsan', 'guide-bus', 'library') if disk(p + '.html') is not None), None)
    if name: rule(all((r[0], one(r[1], 'location')) == (301, [f'{"https" if T else "http"}://{NAME}/{d}{name}.html']) for d in ('', 'en/') if disk(d + name + '.html') is not None for r in [g(f'/{d}{name}')]), f'/{name} leads to /{name}.html', f'/{name} 自动转到 /{name}.html')
    st = g('/update-status.txt', gzip=False)
    if disk('update-status.txt') is not None: rule(st[0] == 200 and st[2] == disk('update-status.txt') and 'utf-8' in str(one(st[1], 'content-type')).lower() and (not head or cc(st) == ['no-cache']), 'the note of the updater', '更新程序的记录')
    rule(not same(before['member'], before['member2'], member()), 'member service: as before', '会员服务：和原来一样')
    rule(lead() == before['lead'], 'other spellings of the address: as before', '别的网址写法：和原来一样')
    if os.path.isfile(UPROG) and os.path.exists(UPD + '/web.txt') and before['find']: rule(find() == before['find'], 'the updater finds the website', '更新程序照样能用')
    return rows, bad


def first(root, end):
    """A program that the home page really names."""
    m = [x.decode() for x in re.findall(rb'<script[^>]*?src="/?(assets/[\w./-]+\.js)["?]', read(f'{root}/index.html'))]
    return next((x for x in m if os.path.isfile(f'{root}/{x}') and os.path.getsize(f'{root}/{x}') > 3000), '')


def find():
    code, t = run(sys.executable, '-I', UPROG, 'find', t=200); return t.strip().split('\n')[-1] if code == 0 else ''


def curl2(path):
    code, t = run('curl', '-sS', '--http2', '-m', '30', '-o', '/dev/null', '-w', '%{http_version} %{http_code}', '--resolve', f'{NAME}:443:127.0.0.1', f'https://{NAME}{path}'); return t.strip()


def h2able(mods, names):
    """Newer transfer only if nothing else changes: event mode, the module lies there, no shared certificate, and curl here can test it."""
    if not TLS[0]: return 'the website has no https', '网站没有 https'
    if 'mpm_event' not in mods: return 'the web server runs in another mode (' + ', '.join(sorted(m for m in mods if m.startswith('mpm_'))) + ')', '服务器的运行方式不合适'
    if any(m == 'php' or re.fullmatch(r'php\d*', m) for m in mods): return 'PHP runs inside the web server', '服务器里直接运行着 PHP'
    if 'http2' not in mods and not os.path.isfile(H2FILE): return 'the module http2 is not installed', '服务器没有装这个模块'
    cert = kind(NAME)[1]
    if any(fits(n, c.lower()) for n in names for c in cert): return 'the certificate is shared with another website', '两个网站共用一张证书，会影响另一个网站'
    if 'HTTP2' not in run('curl', '-V')[1]: return 'it cannot be tested on this server', '这台服务器上没法检查'


def attempt(b, h2, mods, version, before, names):
    """One try: put in, test, reload, ask. Returns the wrong answers and the list of answers."""
    shape0 = shape(blocks()); place(b['file'], b['start'], h2, 'http2' not in mods); ok, t = tested()
    if not ok: return ['the test of the settings (apache2ctl configtest): ' + t], []
    if shape(blocks()) != shape0: return ['the site blocks are not the same as before'], []
    if not reload(): return ['the web server did not take the settings'], []
    for n in range(3):
        rows, bad = look(b['root'] or read(UPD + '/web.txt').decode().strip(), modules(), version, before)
        if h2:
            got = [curl2(p) for p in ('/', '/sw.js', '/api/member', '/no-such-page-7431')]; want = ['2 200', '2 200', f'2 {before["member"]["/api/member"][0]}', '2 404']
            rows.append((got == want and kind(NAME)[0] == 'h2', 'newer transfer (HTTP/2)', '新的传输方式（HTTP/2）')); bad += [] if rows[-1][0] else [f'newer transfer (HTTP/2): {got}']
        d = same(before['others'], before['others2'], others(names)); rows.append((not d, f'{OTHER} and {len(names) - 1} other names: exactly as before', f'{OTHER}：和原来一模一样')); bad += [f'other website: {x}' for x in d[:4]]
        if not bad: break
        time.sleep(3)
    return bad, rows


# ---------- only for the privacy note: which companies the service behind /api/ works with. Looks, changes nothing, and shows names from these two lists and nothing else
AI = (('OpenAI', 'openai'), ('Anthropic', 'anthropic'), ('Google Gemini', 'generativelanguage|generativeai|gemini'), ('Microsoft Azure', r'openai\.azure|azure\.com/openai'), ('Amazon Bedrock', 'bedrock-runtime|bedrock_runtime'), ('OpenRouter', 'openrouter'), ('DeepSeek', 'deepseek'),
      ('Alibaba Cloud', 'dashscope|qwen'), ('Moonshot', 'moonshot'), ('Zhipu', 'bigmodel|zhipu'), ('Volcengine', r'volces|doubao'), ('xAI', r'api\.x\.ai'), ('Mistral', 'mistral'), ('Groq', 'groq'), ('Perplexity', 'perplexity'), ('Cohere', r'cohere\.(?:ai|com)|cohere_api'), ('NAVER', 'clovastudio|hyperclova'), ('Upstage', r'upstage\.ai|upstage_api'), ('own server (Ollama)', 'ollama|:11434'))
MAIL = (('Google Gmail', r'smtp\.gmail|gmail\.googleapis'), ('Amazon SES', r'email-smtp|amazonses|sesv2|client\(.ses.'), ('Resend', r'api\.resend|resend\.com|\bresend\b.{0,20}(?:key|import)'), ('SendGrid', 'sendgrid'), ('Mailgun', 'mailgun'), ('Postmark', r'postmarkapp|postmark_'), ('Brevo', 'brevo|sendinblue'), ('Mailjet', 'mailjet'),
        ('NAVER', r'smtp\.naver|worksmobile'), ('Kakao', r'smtp\.(?:daum|kakao)'), ('Tencent', r'smtp\.(?:exmail\.)?qq|exmail\.qq|tencentcloudapi'), ('NetEase', r'smtp\.(?:163|126|ym\.163)'), ('Alibaba Cloud', r'smtpdm|dm\.aliyun|qiye\.aliyun'), ('Microsoft', r'smtp\.office365|smtp-mail\.outlook|graph\.microsoft'), ('Zoho', r'smtp\.zoho|zeptomail'), ('own server (sendmail)', r'/usr/sbin/sendmail|smtplib\.smtp\(.(?:localhost|127\.0\.0\.1)'))


def listeners(port):
    """The programs that listen on this port (as ss -ltnp shows them)."""
    sockets = {'socket:[' + x[9] + ']' for f in ('/proc/net/tcp', '/proc/net/tcp6') if os.path.exists(f) for x in (l.split() for l in read(f).decode().split('\n')[1:]) if len(x) > 9 and x[3] == '0A' and x[1].endswith(f':{port:04X}')}; pids = []
    for p in (p for p in os.listdir('/proc') if p.isdigit()):
        try:
            if any(os.readlink(f'/proc/{p}/fd/{n}') in sockets for n in os.listdir(f'/proc/{p}/fd')): pids.append(p)
        except OSError: pass
    return pids[:4]


def service_texts(b, root):
    """Texts of the program that answers for /api/: its files, its settings, its environment."""
    t = ''.join(read(b['file']).decode('latin-1').splitlines(True)[b['start']:(b['end'] or b['start']) + 1])
    for p in re.findall(r'(?im)^\s*Include(?:Optional)?\s+"?([^"\n]+?)"?\s*$', t) + [A + '/conf-enabled/*.conf']:
        for f in sorted(glob.glob(p if p.startswith('/') else A + '/' + p))[:20]: t += '\n' + read(f).decode('latin-1')
    m = re.search(r'(?im)^[^#\n]*/api\b[^\n]*?(?:127\.0\.0\.1|localhost|\[::1\]):(\d{2,5})', t) or re.search(r'(?im)^\s*ProxyPass\w*\s[^\n]*?(?:127\.0\.0\.1|localhost|\[::1\]):(\d{2,5})', t)
    if not m: return []
    pids = listeners(int(m[1])); files, folders, out = [], [], []
    for pid in pids:
        P = '/proc/' + pid; cwd = os.readlink(P + '/cwd'); out.append(read(P + '/environ').replace(b'\0', b'\n'))
        files += [f for f in (os.path.realpath(os.path.join(cwd, a)) for a in read(P + '/cmdline').decode('utf8', 'replace').split('\0')[1:] if a and not a.startswith('-')) if os.path.isfile(f)]
        folders += [cwd]; u = re.search(r'([^/\s]+\.service)', read(P + '/cgroup').decode('utf8', 'replace'))
        if u: files += [f for f in re.findall(r'(/[^\s()]+)', run('systemctl', 'show', '-p', 'EnvironmentFiles', '-p', 'FragmentPath', u[1], t=10)[1]) if os.path.isfile(f)]
    folders += [os.path.dirname(f) for f in files if f.endswith(('.py', '.js', '.mjs', '.cjs', '.ts', '.php', '.jar'))]; size = 0
    for d in dict.fromkeys(os.path.realpath(x) for x in folders):
        if d.count('/') < 2 or d in ('/usr/bin', '/usr/local/bin') or root.startswith(d) or d.startswith(root): files += [d + '/.env'] if os.path.isfile(d + '/.env') else []; continue      # not the whole disk, not the pages of the website
        for dp, ds, fs in os.walk(d):
            ds[:] = [x for x in ds if x not in ('node_modules', '.git', 'venv', '.venv', '__pycache__', 'site-packages', 'logs', 'data', 'uploads') and dp.count('/') - d.count('/') < 4]
            files += [os.path.join(dp, x) for x in fs if x.startswith('.env') or x.endswith(('.py', '.js', '.mjs', '.cjs', '.ts', '.json', '.toml', '.yaml', '.yml', '.env', '.conf', '.cfg', '.ini'))][:400]
            if len(files) > 2000: break
    for f in list(dict.fromkeys(files))[:2000]:
        try: n = os.path.getsize(f)
        except OSError: continue
        if n <= 600000 and size < 30 << 20: out.append(read(f)); size += n
    return out


def partners(b, root):
    say('>>> for the privacy note: only looked, nothing changed | 写隐私说明要用：只看了一眼，没有改动'); T = [x.decode('utf8', 'replace').lower() for x in service_texts(b, root)]
    for en, zh, L in (('questions to Ask Jeju may go to', '“问济州”的问题可能转给', AI), ('sign-in codes are sent through', '登录验证码通过谁发', MAIL)):
        found = [n for n, p in L if any(re.search(p, x) for x in T)]; say(f'    {en} | {zh}：', ', '.join(found) if found else 'not found out | 没有看出来' if T else 'the program was not found | 没有找到程序')
    f = '/etc/logrotate.d/apache2'; t = re.sub(r'#.*', '', read(f).decode('latin-1')) if os.path.isfile(f) else ''; e, n = re.search(r'\b(daily|weekly|monthly)\b', t), re.search(r'\brotate\s+(\d+)', t)
    say('    the list of visits is kept for | 访问记录保留：', f'{int(n[1]) * dict(daily=1, weekly=7, monthly=30)[e[1]]} days | 天' if e and n else 'not found out | 没有看出来')


def quietly(f, *a):
    """An extra that must never disturb: at most 20 seconds, no fault gets out."""
    def late(*_): raise TimeoutError
    old = signal.signal(signal.SIGALRM, late); signal.alarm(20)
    try: f(*a)
    except Exception as e: say(f'    not found out ({type(e).__name__}) | 没有看出来')
    finally: signal.alarm(0); signal.signal(signal.SIGALRM, old)


def show(rows):
    for ok, en, zh in rows: say('    ' + ('ok   ' if ok else 'WRONG'), en, '|', zh)


def setup():
    say('>>> 1 of 4  looking (nothing is changed yet) | 先看一遍，还没有改动')
    ok, t = tested()
    if not ok: raise Stop(f'the settings of the web server already contain an error, before any change: {t}', '服务器原来的设置里就有错误，要先弄清楚')
    m = re.search(r'Apache/(\d+)\.(\d+)\.(\d+)', run('apache2ctl', '-v')[1]); version = tuple(map(int, m.groups())) if m else (0, 0, 0); mods = modules(); b, port, names = choose(); TLS[0] = port == '443'
    root = b['root'] or (read(UPD + '/web.txt').decode().strip() if os.path.exists(UPD + '/web.txt') else '')
    if not os.path.isfile(root + '/index.html') or not os.path.isfile(root + '/404.html'): raise Stop('the folder of the website was not found, or 404.html is missing in it', '没有找到网站文件夹，或者里面没有“找不到页面”的提示页')
    say(f'    Apache {".".join(map(str, version))}, {b["file"]} line {b["start"] + 1}, port {port}'); say(f'    {root}')
    if ask(NAME, '/', TLS[0])[0] != 200: raise Stop('the website does not answer from here, so nothing could be checked afterwards', '从服务器上打不开网站，改了也没法检查')
    before = dict(member=member(), member2=member(), lead=lead(), others=others(names), others2=others(names), find=find() if os.path.isfile(UPROG) else '')
    if before['others'][OTHER, True, '/', True][0] != 200 and TLS[0]: raise Stop(f'{OTHER} does not answer from here, so it could not be checked afterwards', f'从服务器上打不开 {OTHER}，改了也没法确认它没变')
    out = [n for n in ('deflate', 'filter', 'headers', 'alias') if n not in mods]; no = h2able(mods, names)
    conf = SETTINGS
    if version < (2, 4, 58): out.append('DeflateAlterETag (needs Apache 2.4.58)'); globals()['SETTINGS'] = conf = re.sub(r'(?m)^\s*DeflateAlterETag.*\n', '', conf).replace(' application/json image/svg+xml application/manifest+json', '')
    if out: say('    left out, because the server does not have it:', ', '.join(out), '| 服务器没有这些模块，相关的几条先不改')
    say('>>> 2 of 4  copy of the old settings | 留一份原来的设置'); keep = Keep(b['file']); say('    ' + keep.dir)
    os.makedirs(os.path.dirname(PROG), exist_ok=True)
    if os.path.realpath(__file__) != PROG: write(PROG, read(__file__))
    say('>>> 3 of 4  putting the settings in, testing, asking the live website (1 to 2 minutes) | 改好、测试、向网站提问，约 1 到 2 分钟')
    done = False; note = ''
    try:
        bad, rows = attempt(b, not no, mods, version, before, names)
        if bad and not no:      # the newer transfer is the only optional part: once more without it
            show(rows); say('    not right:', '; '.join(bad)[:400]); say('    going back, once more without the newer transfer | 退回去，不带新的传输方式再试一次')
            if not keep.back(): raise Stop('the old settings could not be put back completely', '没能完全退回去')
            no = ('it did not answer correctly here', '在这台服务器上不正常'); bad, rows = attempt(b, False, mods, version, before, names)
        show(rows)
        done = not bad
        if bad: raise Stop('one answer was not right: ' + '; '.join(bad)[:500], '有一项不对')
    finally:
        if not done:
            for s in (signal.SIGINT, signal.SIGTERM, signal.SIGQUIT): signal.signal(s, signal.SIG_IGN)
            say('>>> taking everything back | 全部退回去')
            try: good = keep.back()
            except Exception as e: good = False; say(f'    {type(e).__name__} {e}')
            late = same(before['others'], before['others2'], others(names)) if good else []
            say('    ' + ('the old settings are in place again, the website answers as before | 原来的设置已经放回，网站正常' if good else f'CAREFUL: please look at {keep.dir} | 注意：没能完全退回去，请马上把这个窗口拍给 Claude'))
            if late: say(f'    note: {late[0]} differs although everything is back: that change came from somewhere else | {OTHER} 刚好被别处改动，和这次无关，过一会儿再贴一次')
    say('>>> 4 of 4  done | 完成')
    if no: note = f'The newer transfer (HTTP/2) stays off: {no[0]}. | 新的传输方式先不开：{no[1]}'; say('    ' + note)
    quietly(partners, b, root)
    box('FINISHED. The settings of jejuhow.com are in place.', '完成：jejuhow.com 的服务器设置已经改好，njh-dmc.com 没有动。', 'You can close this window. | 可以关掉这个窗口了。', '', 'Take it back (only if needed) | 想退回去时才贴这一行：', f'sudo python3 -I {PROG} remove')


def remove():
    ports = blocks(); files = sorted({b['file'] for x in ports.values() for _, g in x for b in g if OWN.encode() in read(b['file'])})
    if not files and not os.path.exists(OWN): box('Nothing to take back: the settings are not there.', '没有需要退回的设置。'); return
    TLS[0] = bool(ports.get('443')); names = neighbours(ports); before, twice = others(names), others(names); ours = os.path.islink(H2LINK) and os.path.exists(H2MARK); keeps = [Keep(f) for f in files] or [Keep(OWN)]; done = False
    try:
        for f in files: write(f, b''.join(l for l in read(f).splitlines(True) if OWN.encode() not in l))
        if os.path.exists(OWN): os.unlink(OWN)
        if ours: os.unlink(H2LINK)
        ok, t = tested()
        if not ok or not reload(): raise Stop('the web server did not accept it: ' + t, '服务器没有接受')
        d = same(before, twice, others(names)); r = ask(NAME, '/', TLS[0])
        if d or r[0] != 200: raise Stop('one answer was not right: ' + ', '.join(d or ['home page']), '有一项不对')
        done = True
    finally:
        if not done:
            for k in keeps: k.back()
            if ours and not os.path.lexists(H2LINK): write(H2MARK, b''); os.symlink('../mods-available/http2.load', H2LINK); reload()
            say('    everything stays as it was before this command | 保持运行这一行之前的样子')
    if os.path.exists(H2MARK): os.unlink(H2MARK)
    tidy()
    box('TAKEN BACK. jejuhow.com has its old settings again.', '已经退回：jejuhow.com 用回原来的设置，njh-dmc.com 没有动。')


def main():
    os.umask(0o022); os.environ['PATH'] = os.environ.get('PATH', '') + ':/usr/sbin:/sbin'; os.environ['LC_ALL'] = 'C'
    signal.signal(signal.SIGHUP, signal.SIG_IGN); signal.signal(signal.SIGPIPE, signal.SIG_IGN)
    def end(*_): raise Stop('it was interrupted', '中途被打断')
    signal.signal(signal.SIGTERM, end); signal.signal(signal.SIGINT, end); signal.signal(signal.SIGQUIT, end); signal.signal(signal.SIGTSTP, signal.SIG_IGN); code = 0
    try:
        if sys.argv[1:] not in ([], ['remove']): raise Stop('server.py, or server.py remove', '这一行没有贴完整')
        if os.geteuid(): raise Stop('it has to be started with sudo', '要用 sudo 运行')
        for n in ('apache2ctl', 'systemctl', 'curl'):
            if not shutil.which(n): raise Stop(f'the program {n} is missing on this server', f'服务器上没有 {n}')
        for d in (A, '/var/lib', '/opt'):
            if shutil.disk_usage(d).free < 20 << 20: raise Stop(f'the disk is full ({d})', '服务器的硬盘满了，要先腾出地方')
        os.makedirs(HOME, mode=0o755, exist_ok=True); mine = open(HOME + '/lock', 'w')
        try: fcntl.flock(mine, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError: raise Stop('it is already running in another window', '另一个窗口里正在运行')
        if os.path.isdir(UPD):      # the updater waits as long as this runs
            up = open(UPD + '/lock', 'a')
            for n in range(120):
                try: fcntl.flock(up, fcntl.LOCK_EX | fcntl.LOCK_NB); break
                except OSError:
                    if not n: say('    the updater is just working, waiting for it | 更新程序正在工作，等它做完')
                    time.sleep(5)
            else: raise Stop('the updater has been working for ten minutes, please try again later', '更新程序一直在忙，请过一会儿再贴一次')
        remove() if sys.argv[1:] else setup()
    except Stop as e: code = 1; box('STOP - ' + str(e.args[0]), '停下了：' + (e.args[1] if len(e.args) > 1 else ''), 'Please send a picture of this window. | 请把这个窗口拍给 Claude。')
    except Exception as e: code = 1; box(f'STOP - unexpected: {type(e).__name__} {str(e)[:200]}', '停下了：遇到没料到的情况', 'Please send a picture of this window. | 请把这个窗口拍给 Claude。')
    try:
        with open(HOME + '/log.txt', 'a', encoding='utf8') as f: f.write(time.strftime('=== %Y-%m-%d %H:%M UTC\n', time.gmtime()) + '\n'.join(LOG) + '\n')
    except OSError: pass
    return code


if __name__ == '__main__': sys.exit(main())

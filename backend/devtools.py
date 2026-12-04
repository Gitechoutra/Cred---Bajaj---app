"""Developer setup helpers behind `python manage.py init-env` and `python manage.py doctor`.

Deliberately does not import the app (portal) at module level: init-env must work before a valid
.env exists, and doctor must report problems instead of crashing on them."""

import os
import re
import secrets
import shutil
import subprocess
import sys
from datetime import date

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENV = os.path.join(BASE_DIR, '.env')
EXAMPLE = os.path.join(BASE_DIR, '.env.example')
FRONTEND = os.path.join(os.path.dirname(BASE_DIR), 'frontend')
MIN_PY = (3, 11)
MIN_NODE = (20, 19)
LINE = re.compile(r'^\s*([A-Z][A-Z0-9_]*)\s*=(.*)$')
PLACEHOLDER_DB_PASSWORD = 'YOUR_MYSQL_PASSWORD'


def _secret():
    return secrets.token_urlsafe(48)


def _fernet():
    from cryptography.fernet import Fernet
    return Fernet.generate_key().decode()


# value generators for secrets that must never keep the example's placeholder
SECRETS = {'APP_SECRET_KEY': _secret, 'JWT_SECRET_KEY': _secret, 'MPIN_PEPPER': _secret, 'DATA_ENCRYPTION_KEY': _fernet}


def parse(path):
    """{KEY: (line_index, raw_value_without_comment)} for every KEY=value line."""
    out, lines = {}, open(path, encoding='utf-8').read().splitlines()
    for i, line in enumerate(lines):
        m = LINE.match(line)
        if m:
            value = re.split(r'\s+#', m.group(2), maxsplit=1)[0].strip()
            out[m.group(1)] = (i, value)
    return out, lines


def _is_placeholder(value):
    return not value or value.startswith('change-me')


def init_env(mysql_password=None, echo=print, prompt=None):
    """Create backend/.env from .env.example (or complete an existing one). Never changes a value that
    is already set — only fills generated secrets where they are empty / placeholders and appends
    settings that newer versions of .env.example added. Returns a list of what changed."""
    changes = []
    if not os.path.exists(ENV):
        shutil.copyfile(EXAMPLE, ENV)
        changes.append('created backend/.env from .env.example')
    example, example_lines = parse(EXAMPLE)
    current, lines = parse(ENV)

    # 1) settings added to .env.example since this .env was made (e.g. after a git pull)
    missing = [k for k in example if k not in current]
    if missing:
        lines += ['', f'# --- Added by "python manage.py init-env" on {date.today():%Y-%m-%d}: new settings from .env.example ---']
        lines += [example_lines[example[k][0]] for k in missing]
        changes.append('added new settings: ' + ', '.join(missing))
        current = {**current, **{k: (len(lines) - len(missing) + i, example[k][1]) for i, k in enumerate(missing)}}

    # 2) generated secrets
    for key, gen in SECRETS.items():
        if key in current and _is_placeholder(current[key][1]):
            lines[current[key][0]] = f'{key}={gen()}'
            changes.append(f'generated {key}')

    # 3) the MySQL password in DATABASE_URL
    if 'DATABASE_URL' in current and PLACEHOLDER_DB_PASSWORD in current['DATABASE_URL'][1]:
        if mysql_password is None and prompt is not None:
            mysql_password = prompt()
        if mysql_password:
            from urllib.parse import quote
            url = current['DATABASE_URL'][1].replace(PLACEHOLDER_DB_PASSWORD, quote(mysql_password, safe=''))
            lines[current['DATABASE_URL'][0]] = f'DATABASE_URL={url}'
            changes.append('set the MySQL password in DATABASE_URL')
        else:
            echo('! DATABASE_URL still has YOUR_MYSQL_PASSWORD - put your MySQL password there (backend/.env).')

    if changes:
        with open(ENV, 'w', encoding='utf-8', newline='\n') as f:
            f.write('\n'.join(lines) + '\n')
    return changes


# ── doctor ──────────────────────────────────────────────────────────────────

class Report:
    def __init__(self, echo):
        self.echo, self.problems = echo, 0

    def ok(self, msg):
        self.echo(f'  OK    {msg}')

    def warn(self, msg):
        self.echo(f'  WARN  {msg}')

    def bad(self, msg, fix=None):
        self.problems += 1
        self.echo(f'  FAIL  {msg}' + (f'\n        -> {fix}' if fix else ''))


def _requirements():
    pins = {}
    for line in open(os.path.join(BASE_DIR, 'requirements.txt'), encoding='utf-8'):
        line = line.split('#')[0].strip()
        m = re.match(r'^([A-Za-z0-9_.\-]+)(\[[^\]]*\])?==([^\s;]+)', line)
        if m:
            pins[m.group(1)] = m.group(3)
    return pins


def _version(cmd):
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=20, shell=(os.name == 'nt')).stdout.strip()
        nums = re.findall(r'\d+', out)
        return tuple(int(n) for n in nums[:3]) if nums else None
    except (OSError, subprocess.SubprocessError):
        return None


def _stale_node_modules(lock, stamp):
    """Do the installed packages (node_modules/.package-lock.json) differ from package-lock.json?"""
    import json
    if not (os.path.exists(lock) and os.path.exists(stamp)):
        return os.path.exists(lock)
    want = json.load(open(lock, encoding='utf-8')).get('packages', {})
    have = json.load(open(stamp, encoding='utf-8')).get('packages', {})
    return any(k.startswith('node_modules/') and not v.get('optional') and have.get(k, {}).get('version') != v.get('version')
               for k, v in want.items())


def frontend_needs_install():
    """True when frontend/node_modules is missing or differs from package-lock.json (used by the setup scripts)."""
    mods = os.path.join(FRONTEND, 'node_modules')
    return not os.path.isdir(mods) or _stale_node_modules(os.path.join(FRONTEND, 'package-lock.json'),
                                                         os.path.join(mods, '.package-lock.json'))


def _git_modified(path):
    """Is a tracked file changed locally? None when git is not available."""
    import subprocess
    try:
        out = subprocess.run(['git', 'status', '--porcelain', '--', path], cwd=os.path.dirname(path),
                             capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.returncode == 0 and bool(out.stdout.strip())


def doctor(echo=print):
    r = Report(echo)
    echo('Python / backend packages')
    py = sys.version_info[:3]
    (r.ok if py >= MIN_PY else r.bad)(f'Python {".".join(map(str, py))}' + ('' if py >= MIN_PY else f' - need {MIN_PY[0]}.{MIN_PY[1]}+'))
    if sys.prefix == sys.base_prefix:
        r.warn('not running inside a virtualenv (backend/venv) - packages may be the system ones')
    from importlib.metadata import PackageNotFoundError, version
    wrong = []
    for name, want in _requirements().items():
        try:
            have = version(name)
            if have != want:
                wrong.append(f'{name} {have} (needs {want})')
        except PackageNotFoundError:
            wrong.append(f'{name} missing')
    if wrong:
        r.bad('packages differ from requirements.txt: ' + ', '.join(wrong[:8]) + (' ...' if len(wrong) > 8 else ''),
              'pip install -r requirements.txt')
    else:
        r.ok('all packages match requirements.txt')

    echo('Configuration (backend/.env)')
    if not os.path.exists(ENV):
        r.bad('backend/.env not found', 'python manage.py init-env')
        return r.problems
    example, _ = parse(EXAMPLE)
    current, _ = parse(ENV)
    missing = [k for k in example if k not in current]
    if missing:
        r.bad('settings missing from .env (added in newer versions): ' + ', '.join(missing),
              'python manage.py init-env   (adds them with their default values)')
    else:
        r.ok('.env has every setting in .env.example')
    weak = [k for k in SECRETS if k in current and _is_placeholder(current[k][1])]
    if weak:
        r.bad('secrets not set: ' + ', '.join(weak), 'python manage.py init-env   (generates them)')
    if PLACEHOLDER_DB_PASSWORD in current.get('DATABASE_URL', (0, ''))[1]:
        r.bad('DATABASE_URL still contains YOUR_MYSQL_PASSWORD', 'put your MySQL password in DATABASE_URL')
    try:
        sys.path.insert(0, BASE_DIR)
        from portal.settings import config, validate_config
        validate_config(config)
        r.ok(f"configuration valid (APP_ENV={config['APP_ENV']})")
    except RuntimeError as e:
        r.bad(str(e), 'edit backend/.env')
        return r.problems

    echo('Database')
    try:
        from sqlalchemy.engine import make_url
        from portal import db
        from portal.migrate import schema_status
        url = make_url(config['SQLALCHEMY_DATABASE_URI'])
        db.init_engine(config)
        from sqlalchemy import create_engine, text
        server = create_engine(url.set(database=None)) if url.drivername.startswith('mysql') else None
        if server is not None:
            with server.connect() as c:
                exists = c.execute(text('SELECT 1 FROM information_schema.schemata WHERE schema_name=:n'),
                                   {'n': url.database}).first()
            server.dispose()
            r.ok(f'MySQL reachable at {url.host}:{url.port or 3306} as {url.username}')
            if not exists:
                r.bad(f"database '{url.database}' does not exist yet", 'python manage.py db upgrade   (creates it)')
                return r.problems
        st = schema_status()
        if st['empty']:
            r.bad('database is empty', 'python manage.py db upgrade')
        elif not st['current']:
            r.bad('tables exist but no migration record', 'see migrations/README.md (db stamp-head)')
        elif st['pending']:
            r.bad(f"schema out of date (at {', '.join(st['current'])}, latest {', '.join(st['head'])})",
                  'python manage.py db upgrade')
        else:
            r.ok(f"schema up to date ({', '.join(st['current'])})")
        if len(st['head']) > 1:
            r.bad('migrations have several heads: ' + ', '.join(st['head']),
                  'python manage.py db merge-heads   (then commit the new migration)')
    except Exception as e:                                  # noqa: BLE001
        msg = str(getattr(e, 'orig', e))
        fix = ('check the MySQL password in DATABASE_URL' if 'Access denied' in msg else
               'start the MySQL server' if "Can't connect" in msg or '2003' in msg else None)
        r.bad(f'{e.__class__.__name__}: {msg[:200]}', fix)

    echo('Frontend')
    node = _version(['node', '--version'])
    if node is None:
        r.bad('Node.js not found', f'install Node.js {MIN_NODE[0]}.{MIN_NODE[1]}+ (LTS)')
    else:
        (r.ok if node[:2] >= MIN_NODE else r.bad)(f'Node.js {".".join(map(str, node))}'
                                                  + ('' if node[:2] >= MIN_NODE else f' - need {MIN_NODE[0]}.{MIN_NODE[1]}+'))
    mods, lock = os.path.join(FRONTEND, 'node_modules'), os.path.join(FRONTEND, 'package-lock.json')
    stamp = os.path.join(mods, '.package-lock.json')
    if not os.path.isdir(mods):
        r.bad('frontend packages not installed', 'cd frontend && npm ci')
    elif _stale_node_modules(lock, stamp):
        r.bad('installed frontend packages differ from package-lock.json (changed by a pull)', 'cd frontend && npm ci')
    else:
        r.ok('frontend packages installed')
    if _git_modified(lock):
        # A locally rewritten lockfile makes the next `git pull` that touches it fail with
        # "Your local changes ... would be overwritten by merge".
        r.warn('frontend/package-lock.json has local changes - the next git pull can fail because of it. Unless you '
               'added a package on purpose, undo it:  git checkout -- frontend/package-lock.json  then  cd frontend && npm ci')

    echo('')
    echo('All good - start with:  python app.py   and   cd frontend && npm run dev' if not r.problems
         else f'{r.problems} problem(s) found - run the suggested commands, or simply:  ./setup.ps1  (Windows) / ./setup.sh')
    return r.problems

"""Monthly backup of the live Supabase data to this PC (docs/BACKUP_PLAN.md, docs/BACKUP_AND_RESTORE.md).

Read-only towards Supabase: it dumps the database with pg_dump, downloads every file of the storage bucket, counts the rows
of every table, and checks the dump can be read. Nothing is written to Supabase.

    python scripts/backup/backup_supabase.py                 # backup into D:\\Backups\\EducationAI\\<date>
    python scripts/backup/backup_supabase.py --test-restore  # also restore into a throwaway Docker Postgres and compare

Secrets come from backend/.env and only ever travel in environment variables or request headers; they are never printed or
written into the backup folder.
"""
import argparse
import concurrent.futures
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
import urllib.parse
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ENV_FILE = REPO / 'backend' / '.env'
DEFAULT_DEST = Path(r'D:\Backups\EducationAI')
KEEP = 12
FAILED_MARKER = 'LAST_BACKUP_FAILED.txt'
FOLDER_RE = re.compile(r'^\d{4}-\d{2}-\d{2}(_\d{6})?(_FAILED)?$')
# A drop smaller than this many rows is noise (a single deleted draft), not a mass delete.
DROP_MIN_ROWS = 5
DROP_SHARE = 0.10
# Supabase's own internals: they can't be read by the postgres role or are rebuilt by Supabase, and a restore never needs them.
SKIP_SCHEMAS = ['realtime', 'supabase_functions', 'pgsodium', 'pgsodium_masks', 'vault', 'graphql', 'graphql_public',
                'extensions', 'net', 'supabase_migrations', '_realtime', 'pgbouncer', 'cron']
COUNTED_SCHEMAS = ('public', 'auth', 'storage')
TEST_IMAGE = 'pgvector/pgvector:pg17'  # the app uses pgvector columns, which a plain postgres image cannot restore


# ── Pure helpers (unit-tested in test_backup_supabase.py) ─────────────────────────────────────────────────────────────

def read_env(path):
    env = {}
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        m = re.match(r'\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$', line)
        if m and not line.lstrip().startswith('#'):
            env[m.group(1)] = m.group(2).strip('"').strip("'")
    return env


def session_dsn_parts(database_url):
    """Connection parts for Supabase's *session* pooler: the app talks to the transaction pooler (port 6543), which
    breaks pg_dump; the session pooler is the same host on port 5432."""
    u = urllib.parse.urlparse(database_url)
    port = u.port or 5432
    if 'pooler.supabase.com' in (u.hostname or '') and port == 6543:
        port = 5432
    return {
        'host': u.hostname, 'port': port, 'user': urllib.parse.unquote(u.username or ''),
        'password': urllib.parse.unquote(u.password or ''), 'dbname': (u.path or '/postgres').lstrip('/') or 'postgres',
    }


def compare_counts(previous, current):
    """Tables whose row count fell sharply since the last backup: the sign of a mass delete."""
    drops = []
    for table, before in sorted(previous.items()):
        after = current.get(table)
        if after is None:
            drops.append({'table': table, 'before': before, 'after': None, 'note': 'table gone'})
        elif before - after >= DROP_MIN_ROWS and (before - after) / before > DROP_SHARE:
            drops.append({'table': table, 'before': before, 'after': after,
                          'note': f'-{before - after} rows ({(before - after) / before:.0%})'})
    return drops


def folders_to_delete(names, keep=KEEP):
    """Old backup folders to remove: everything past the newest `keep` good ones, and failed runs older than the newest
    good one. Only names this script makes are ever considered."""
    ours = sorted((n for n in names if FOLDER_RE.match(n)), reverse=True)
    good = [n for n in ours if not n.endswith('_FAILED')]
    doomed = good[keep:]
    if good:
        doomed += [n for n in ours if n.endswith('_FAILED') and n[:-len('_FAILED')] < good[0]]
    return sorted(doomed)


def human(n):
    for unit in ('B', 'KB', 'MB', 'GB'):
        if n < 1024 or unit == 'GB':
            return f'{n:.0f} {unit}' if unit == 'B' else f'{n:.1f} {unit}'
        n /= 1024


# ── Steps ──────────────────────────────────────────────────────────────────────────────────────────────────────────────

class Log:
    def __init__(self, path):
        self.file = open(path, 'a', encoding='utf-8')

    def __call__(self, msg=''):
        line = f'[{dt.datetime.now():%H:%M:%S}] {msg}' if msg else ''
        print(line, flush=True)
        self.file.write(line + '\n')
        self.file.flush()


def find_pg_tool(name):
    if os.environ.get('PG_BIN'):
        return str(Path(os.environ['PG_BIN']) / f'{name}.exe')
    on_path = shutil.which(name)
    if on_path:
        return on_path
    root = Path(r'C:\Program Files\PostgreSQL')
    versions = sorted((p for p in root.glob('*') if (p / 'bin' / f'{name}.exe').exists()),
                      key=lambda p: int(p.name) if p.name.isdigit() else 0, reverse=True)
    if not versions:
        raise SystemExit(f'{name} not found. Install PostgreSQL client tools or set PG_BIN.')
    return str(versions[0] / 'bin' / f'{name}.exe')


def pg_env(parts):
    return {**os.environ, 'PGPASSWORD': parts['password'], 'PGSSLMODE': 'require', 'PGCONNECT_TIMEOUT': '20'}


def dump_database(parts, target, log):
    cmd = [find_pg_tool('pg_dump'), '--format=custom', '--compress=6', '--no-password', f'--file={target}',
           f"--host={parts['host']}", f"--port={parts['port']}", f"--username={parts['user']}", f"--dbname={parts['dbname']}"]
    cmd += [f'--exclude-schema={s}' for s in SKIP_SCHEMAS]
    log(f"Dumping the database (pg_dump, {parts['host']}:{parts['port']})...")
    run = subprocess.run(cmd, env=pg_env(parts), capture_output=True, text=True)
    if run.returncode != 0:
        raise RuntimeError(f'pg_dump failed: {run.stderr.strip()[-2000:]}')
    log(f'Database dump: {human(target.stat().st_size)}')


def check_dump(target, log):
    run = subprocess.run([find_pg_tool('pg_restore'), '--list', str(target)], capture_output=True, text=True)
    if run.returncode != 0:
        raise RuntimeError(f'pg_restore cannot read the dump: {run.stderr.strip()[-1000:]}')
    tables = sum(1 for line in run.stdout.splitlines() if ' TABLE DATA ' in line)
    log(f'Dump check: readable, {tables} tables with data')
    return tables


def connect(parts):
    import psycopg2
    conn = psycopg2.connect(host=parts['host'], port=parts['port'], user=parts['user'], password=parts['password'],
                            dbname=parts['dbname'], sslmode=parts.get('sslmode', 'require'), connect_timeout=20)
    conn.set_session(readonly=True, autocommit=True)
    return conn


def count_rows(conn):
    with conn.cursor() as c:
        c.execute("select table_schema, table_name from information_schema.tables "
                  "where table_type = 'BASE TABLE' and table_schema = any(%s) order by 1, 2", [list(COUNTED_SCHEMAS)])
        tables = c.fetchall()
        counts = {}
        for schema, name in tables:
            c.execute(f'select count(*) from "{schema}"."{name}"')
            counts[f'{schema}.{name}'] = c.fetchone()[0]
    return counts


def list_files(conn, bucket):
    with conn.cursor() as c:
        c.execute("select name, coalesce((metadata->>'size')::bigint, 0) from storage.objects "
                  "where bucket_id = %s order by name", [bucket])
        return [{'name': n, 'size': s} for n, s in c.fetchall()]


def download_files(env, files, target, log):
    import requests

    base = env['SUPABASE_URL'].rstrip('/')
    bucket = env['SUPABASE_BUCKET']
    headers = {'Authorization': f"Bearer {env['SUPABASE_KEY']}", 'apikey': env['SUPABASE_KEY']}
    session = requests.Session()

    def one(item):
        dest = target.joinpath(*item['name'].split('/'))
        dest.parent.mkdir(parents=True, exist_ok=True)
        url = f"{base}/storage/v1/object/{bucket}/{urllib.parse.quote(item['name'])}"
        for attempt in range(3):
            try:
                r = session.get(url, headers=headers, timeout=120)
                if r.status_code == 200:
                    dest.write_bytes(r.content)
                    return None
                error = f'HTTP {r.status_code}'
            except requests.RequestException as e:
                error = type(e).__name__
            time.sleep(2 * (attempt + 1))
        return {'name': item['name'], 'error': error}

    log(f'Downloading {len(files)} files from bucket {bucket}...')
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        failed = [f for f in pool.map(one, files) if f]
    got = sum(p.stat().st_size for p in target.rglob('*') if p.is_file())
    log(f'Files: {len(files) - len(failed)} of {len(files)} downloaded, {human(got)}')
    return failed, got


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def previous_manifest(root, current_name):
    for name in sorted((p.name for p in root.iterdir() if p.is_dir() and FOLDER_RE.match(p.name)), reverse=True):
        if name == current_name or name.endswith('_FAILED'):
            continue
        manifest = root / name / 'manifest.json'
        if manifest.exists():
            data = json.loads(manifest.read_text(encoding='utf-8'))
            if data.get('ok'):
                return name, data
    return None, None


def test_restore(folder, counts, log):
    """Restore the dump into a throwaway local Postgres and check the app's tables hold the same rows."""
    port, password, name = '55432', 'backup-test', f'eai-backup-test-{os.getpid()}'
    log(f'Test restore: starting {TEST_IMAGE} in Docker...')
    subprocess.run(['docker', 'run', '-d', '--rm', '--name', name, '-e', f'POSTGRES_PASSWORD={password}',
                    '-p', f'{port}:5432', TEST_IMAGE], check=True, capture_output=True, text=True)
    try:
        parts = {'host': '127.0.0.1', 'port': int(port), 'user': 'postgres', 'password': password, 'dbname': 'postgres',
                 'sslmode': 'disable'}
        env = {**os.environ, 'PGPASSWORD': password, 'PGSSLMODE': 'disable'}
        for _ in range(60):
            if subprocess.run([find_pg_tool('pg_isready'), '-h', '127.0.0.1', '-p', port], capture_output=True).returncode == 0:
                break
            time.sleep(1)
        time.sleep(2)
        # Supabase roles the dump mentions; creating them keeps the restore log to real problems.
        roles = ['anon', 'authenticated', 'service_role', 'supabase_admin', 'supabase_auth_admin',
                 'supabase_storage_admin', 'authenticator', 'dashboard_user', 'pgbouncer']
        sql = ';'.join(f"do $$begin create role {r}; exception when duplicate_object then null; end$$" for r in roles)
        subprocess.run([find_pg_tool('psql'), '-h', '127.0.0.1', '-p', port, '-U', 'postgres', '-c', sql],
                       env=env, capture_output=True, text=True)
        run = subprocess.run([find_pg_tool('pg_restore'), '--no-owner', '--no-privileges', '-h', '127.0.0.1', '-p', port,
                              '-U', 'postgres', '-d', 'postgres', str(folder / 'database.dump')],
                             env=env, capture_output=True, text=True)
        errors = [line for line in run.stderr.splitlines() if 'error:' in line]
        (folder / 'test_restore_errors.log').write_text('\n'.join(errors), encoding='utf-8')
        conn = connect(parts)
        restored = count_rows(conn)
        conn.close()
        wanted = {t: n for t, n in counts.items() if t.startswith('public.')}
        mismatched = {t: (n, restored.get(t)) for t, n in wanted.items() if restored.get(t) != n}
        log(f'Test restore: {len(wanted) - len(mismatched)} of {len(wanted)} app tables match '
            f'({len(errors)} restore messages, see test_restore_errors.log)')
        for t, (want, got) in list(mismatched.items())[:20]:
            log(f'   MISMATCH {t}: backup {want}, restored {got}')
        return {'tables_checked': len(wanted), 'mismatched': mismatched, 'restore_errors': len(errors)}
    finally:
        subprocess.run(['docker', 'stop', name], capture_output=True)


# ── Main ──────────────────────────────────────────────────────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--dest', type=Path, default=DEFAULT_DEST)
    ap.add_argument('--keep', type=int, default=KEEP)
    ap.add_argument('--test-restore', action='store_true')
    ap.add_argument('--scheduled', action='store_true', help='set by the monthly task; only stops backup_now.bat pausing')
    args = ap.parse_args()

    root = args.dest
    root.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now()
    name = f'{stamp:%Y-%m-%d}'
    if (root / name).exists():
        name = f'{stamp:%Y-%m-%d_%H%M%S}'
    folder = root / name
    folder.mkdir()
    log = Log(folder / 'backup.log')
    log(f'EducationAI backup {name} -> {folder}')

    manifest = {'ok': False, 'started_at': stamp.isoformat(timespec='seconds'), 'folder': name}
    try:
        env = read_env(ENV_FILE)
        parts = session_dsn_parts(env['DATABASE_URL'])
        conn = connect(parts)
        with conn.cursor() as c:
            c.execute('show server_version')
            manifest['server_version'] = c.fetchone()[0]
        dump = folder / 'database.dump'
        dump_database(parts, dump, log)
        manifest['database'] = {'file': dump.name, 'bytes': dump.stat().st_size, 'sha256': sha256(dump),
                                'tables_with_data': check_dump(dump, log), 'skipped_schemas': SKIP_SCHEMAS}
        log('Counting rows in every table...')
        counts = count_rows(conn)
        manifest['row_counts'] = counts
        log(f'Rows counted in {len(counts)} tables')
        files = list_files(conn, env['SUPABASE_BUCKET'])
        conn.close()
        failed, got = download_files(env, files, folder / 'files', log)
        manifest['files'] = {'bucket': env['SUPABASE_BUCKET'], 'count': len(files), 'bytes': got,
                             'failed': failed, 'list': files}
        if failed:
            raise RuntimeError(f'{len(failed)} files could not be downloaded (first: {failed[0]})')

        prev_name, prev = previous_manifest(root, name)
        drops = compare_counts(prev['row_counts'], counts) if prev else []
        manifest['compared_with'] = prev_name
        manifest['drops'] = drops
        if args.test_restore:
            manifest['test_restore'] = test_restore(folder, counts, log)
            if manifest['test_restore']['mismatched']:
                raise RuntimeError('Test restore: some tables did not match (see above)')
        manifest['ok'] = True
        manifest['finished_at'] = dt.datetime.now().isoformat(timespec='seconds')
        (folder / 'manifest.json').write_text(json.dumps(manifest, indent=2, default=str), encoding='utf-8')
    except BaseException as e:
        log(f'BACKUP FAILED: {e}')
        log(traceback.format_exc())
        manifest['error'] = str(e)
        (folder / 'manifest.json').write_text(json.dumps(manifest, indent=2, default=str), encoding='utf-8')
        log.file.close()
        failed_folder = folder.with_name(folder.name + '_FAILED')
        folder.rename(failed_folder)
        (root / FAILED_MARKER).write_text(
            f'The backup of {stamp:%Y-%m-%d %H:%M} failed:\n{e}\n\nDetails: {failed_folder / "backup.log"}\n', encoding='utf-8')
        print(f'\nBACKUP FAILED. Details: {failed_folder / "backup.log"}')
        return 1

    (root / FAILED_MARKER).unlink(missing_ok=True)
    for old in folders_to_delete([p.name for p in root.iterdir() if p.is_dir()], args.keep):
        shutil.rmtree(root / old)
        log(f'Removed old backup {old}')

    total = sum(p.stat().st_size for p in folder.rglob('*') if p.is_file())
    log('')
    log('==================== Backup checked: OK ====================')
    log(f'Folder:   {folder}  ({human(total)})')
    log(f"Database: {human(manifest['database']['bytes'])}, {len(counts)} tables, "
        f"{counts.get('public.students_student', '?')} students, {counts.get('public.examinations_studentmark', '?')} marks")
    log(f"Files:    {manifest['files']['count']} files, {human(manifest['files']['bytes'])}")
    if prev_name:
        if drops:
            log(f'WARNING: since {prev_name}, these tables lost many rows. Check that it was on purpose:')
            for d in drops:
                log(f"   {d['table']}: {d['before']} -> {d['after']}  {d['note']}")
        else:
            log(f'No table lost many rows since {prev_name}.')
    else:
        log('First backup: nothing to compare with yet.')
    log.file.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())

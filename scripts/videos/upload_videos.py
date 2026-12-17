"""Send new and changed guide videos from media/guide to the video host (docs/GUIDE_VIDEO_HOSTING.md).

    python scripts/videos/upload_videos.py --list             # only show what differs, change nothing
    python scripts/videos/upload_videos.py                    # show it, ask, upload, check on the live site
    python scripts/videos/upload_videos.py --only ch6-        # only files whose name starts with this (can be repeated)

It goes straight from this PC to the host, not through GitHub: the videos are too big for git and mostly not in it.
It never deletes anything on the server and never sends a file whose name is not a guide video, poster or caption file.
The login comes from scripts/videos/.env (git-ignored) and is never printed.
"""
import argparse
import concurrent.futures
import contextlib
import ctypes
import ftplib
import http.client
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SETTINGS_FILE = Path(__file__).with_name('.env')
HOLD_FILE = Path(__file__).with_name('hold.txt')
GUIDE = REPO / 'media' / 'guide'
RECORD_FILE = REPO / 'media' / 'guide-upload-record.json'  # media/ is git-ignored
PUBLIC_BASE = 'https://m3d1a.educationai.pk/guide/'

# Also what keeps a .htaccess out: one inside guide/ once broke the CORS rules of the whole host.
NAME_RE = re.compile(r'^(?P<video>[a-z0-9-]+)\.(en|ur)(\.(m|a))?\.(mp4|vtt|poster\.jpg)$')
TEMP_SUFFIX = '.part'
SETTLE_SECONDS = 120  # a file changed a moment ago may still be being written by a recording or publish script
SAMPLE = 64 * 1024
TRIES = 3


class Stop(Exception):
    """A problem to show in plain words, without a traceback."""


def read_settings(path=SETTINGS_FILE):
    if not path.exists():
        raise Stop(f'The settings file is missing: {path}')
    values = {}
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            key, value = line.split('=', 1)
            values[key.strip()] = value.strip()
    for key in ('VIDEO_FTP_HOST', 'VIDEO_FTP_USER', 'VIDEO_FTP_PASSWORD'):
        if not values.get(key):
            raise Stop(f'{key} is empty in {path}')
    return values


class SecureFTP(ftplib.FTP_TLS):
    """Many hosts refuse an encrypted data connection that does not reuse the login's TLS session; ftplib never reuses it."""

    def ntransfercmd(self, cmd, rest=None):
        conn, size = ftplib.FTP.ntransfercmd(self, cmd, rest)
        if self._prot_p:
            conn = self.context.wrap_socket(conn, server_hostname=self.host, session=self.sock.session)
        return conn, size


def connect(settings, context=None):
    # The default context checks the certificate, so the password only ever goes to the real host.
    ftp = SecureFTP(context=context or ssl.create_default_context(), timeout=60)
    try:
        ftp.connect(settings['VIDEO_FTP_HOST'], int(settings.get('VIDEO_FTP_PORT') or 21))
        ftp.login(settings['VIDEO_FTP_USER'], settings['VIDEO_FTP_PASSWORD'])
        ftp.prot_p()
        ftp.voidcmd('TYPE I')
    except ftplib.error_perm as error:
        ftp.close()
        if str(error).startswith('530'):
            raise Stop('The server refused the login. Check the username and password in scripts/videos/.env.') from None
        raise
    except BaseException:
        ftp.close()
        raise
    return ftp


def close(ftp):
    if ftp:
        try:
            ftp.quit()
        except ftplib.all_errors:
            ftp.close()


def list_server(ftp):
    """{name: (size, modified)} of the files in the account's folder."""
    found = {}
    for name, facts in ftp.mlsd(facts=['type', 'size', 'modify']):
        if facts.get('type') == 'file':
            found[name] = (int(facts.get('size', -1)), facts.get('modify', ''))
    return found


def read_hold(path=HOLD_FILE):
    if not path.exists():
        return []
    lines = (line.split('#', 1)[0].strip() for line in path.read_text(encoding='utf-8-sig').splitlines())
    return [line for line in lines if line]


def local_files(guide, only, hold, now=None):
    """(files to consider, {name: why it is left out})."""
    now = now or time.time()
    files, left_out = [], {}
    for path in sorted(guide.iterdir()):
        if not path.is_file() or (only and not path.name.startswith(tuple(only))):
            continue
        stat = path.stat()
        if not NAME_RE.match(path.name):
            left_out[path.name] = 'not a guide video name'
        elif hold and path.name.startswith(tuple(hold)):
            left_out[path.name] = 'on the hold list'
        elif stat.st_size == 0:
            left_out[path.name] = 'empty file'
        elif now - stat.st_mtime < SETTLE_SECONDS:
            left_out[path.name] = 'changed less than 2 minutes ago, may still be being written'
        else:
            files.append(path)
    return files, left_out


def fetch(url, byte_range=None):
    # The random part skips any cache between us and the host, so an old copy can't pass for the new one.
    request = urllib.request.Request(f'{url}?check={time.time_ns()}', headers={'User-Agent': 'video-upload-check'})
    if byte_range:
        request.add_header('Range', 'bytes=%d-%d' % byte_range)
    with urllib.request.urlopen(request, timeout=60) as response:
        if byte_range and response.status != 206:
            raise OSError('the site did not answer a partial request')
        total = response.headers.get('Content-Range', '').rpartition('/')[2] or response.headers.get('Content-Length')
        return response.read(), int(total or -1)


def live_matches(path, base):
    """Whether the live site serves this exact file. Videos are sampled: size, first and last 64 KB."""
    url = base + urllib.parse.quote(path.name)
    size = path.stat().st_size
    for attempt in range(TRIES):
        try:
            if size <= 2 * SAMPLE or path.suffix != '.mp4':
                return fetch(url)[0] == path.read_bytes()
            with path.open('rb') as handle:
                head = handle.read(SAMPLE)
                handle.seek(size - SAMPLE)
                tail = handle.read()
            first, total = fetch(url, (0, SAMPLE - 1))
            return total == size and first == head and fetch(url, (size - SAMPLE, size - 1))[0] == tail
        except urllib.error.HTTPError as error:
            if error.code in (404, 416):
                return False
            problem = error
        except (OSError, http.client.HTTPException) as error:
            problem = error
        time.sleep(attempt)
    raise OSError(f'could not check {path.name} on the live site ({problem})')


def load_record(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def save_record(path, record):
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(record, indent=1, sort_keys=True), encoding='utf-8')
    os.replace(temporary, path)


def mark(path, server_modified):
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns, server_modified]


def compare(files, server, record, base):
    """[(path, 'new' | 'changed')]. Updates `record` so files proven equal are not looked at again next time."""
    todo, unsure = [], []
    for path in files:
        if path.name not in server:
            todo.append((path, 'new'))
        elif server[path.name][0] != path.stat().st_size:
            todo.append((path, 'changed'))
        elif record.get(path.name) != mark(path, server[path.name][1]):
            unsure.append(path)
    if unsure:
        print(f'Comparing {len(unsure)} files of the same size with the live site...', flush=True)
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            for path, same in zip(unsure, pool.map(lambda p: live_matches(p, base), unsure)):
                if same:
                    record[path.name] = mark(path, server[path.name][1])
                else:
                    todo.append((path, 'changed'))
    return sorted(todo, key=lambda item: item[0].name)


def megabytes(size):
    return f'{size / 1e6:.1f} MB'


def show(todo, left_out, up_to_date):
    print(f'\nAlready on the server: {up_to_date} files')
    reasons = {}
    for name, why in left_out.items():
        reasons.setdefault(why, []).append(name)
    for why, names in reasons.items():
        print(f'Left out, {why}: {len(names)} ({", ".join(names[:3])}{", ..." if len(names) > 3 else ""})')
    if not todo:
        print('Nothing to upload.')
        return
    videos = {}
    for path, kind in todo:
        row = videos.setdefault(NAME_RE.match(path.name)['video'], {'new': 0, 'changed': 0, 'size': 0})
        row[kind] += 1
        row['size'] += path.stat().st_size
    print(f'\nTo upload: {len(todo)} files, {megabytes(sum(p.stat().st_size for p, _ in todo))}')
    for video, row in videos.items():
        print(f'  {video}: {row["new"]} new, {row["changed"]} changed, {megabytes(row["size"])}')


def upload_one(ftp, path):
    """Send under a temporary name and swap it in, so a dropped connection never leaves half a video live."""
    before = path.stat()
    temporary = path.name + TEMP_SUFFIX
    with path.open('rb') as handle:
        ftp.storbinary(f'STOR {temporary}', handle, blocksize=256 * 1024)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise OSError('the file changed on this PC while it was being sent')
    if ftp.size(temporary) != before.st_size:
        raise OSError('the server received a different size')
    ftp.rename(temporary, path.name)


def upload_all(todo, open_connection, base, record, record_file):
    failed, ftp = {}, None
    for number, (path, _) in enumerate(todo, 1):
        print(f'[{number}/{len(todo)}] {path.name} ({megabytes(path.stat().st_size)}) ', end='', flush=True)
        started = time.time()
        for attempt in range(1, TRIES + 1):
            try:
                ftp = ftp or open_connection()
                upload_one(ftp, path)
                if not live_matches(path, base):
                    raise OSError('the live site does not show the new file')
                record[path.name] = mark(path, ftp.voidcmd(f'MDTM {path.name}').split()[-1])
                save_record(record_file, record)
                failed.pop(path.name, None)
                print(f'ok, {time.time() - started:.0f}s')
                break
            except (*ftplib.all_errors, OSError) as error:
                failed[path.name] = str(error) or type(error).__name__
                if ftp:
                    ftp.close()
                ftp = None
                if attempt < TRIES:
                    print('retrying... ', end='', flush=True)
                    time.sleep(5 * attempt)
                else:
                    print(f'FAILED: {failed[path.name]}')
    close(ftp)
    return failed


@contextlib.contextmanager
def stay_awake():
    """This laptop suspends everything, uploads included, as soon as its screen turns off."""
    if os.name != 'nt':
        yield
        return
    call = ctypes.windll.kernel32.SetThreadExecutionState
    call(0x80000000 | 0x1 | 0x2)
    try:
        yield
    finally:
        call(0x80000000)


def run(args, settings, guide=GUIDE, record_file=RECORD_FILE, hold_file=HOLD_FILE, context=None, ask=input):
    base = settings.get('VIDEO_PUBLIC_BASE') or PUBLIC_BASE
    files, left_out = local_files(guide, args.only, read_hold(hold_file))
    if not files and not left_out:
        raise Stop('No matching files in media/guide.')

    print(f'Reading the list of files on {settings["VIDEO_FTP_HOST"]}...', flush=True)
    ftp = connect(settings, context)
    try:
        server = list_server(ftp)
    finally:
        close(ftp)  # comparing and waiting for the answer can outlast the server's idle limit
    if not any(NAME_RE.match(name) for name in server):
        raise Stop('The FTP folder holds no guide videos, so it is probably the wrong folder. In cPanel the account\'s '
                   'directory must be m3d1a.educationai.pk/guide. Nothing was uploaded.')

    record = load_record(record_file)
    todo = compare(files, server, record, base)
    save_record(record_file, record)
    show(todo, left_out, len(files) - len(todo))
    if not todo or args.list:
        return 0
    if not args.yes and ask('\nUpload these to the live site? Type yes: ').strip().lower() not in ('y', 'yes'):
        print('Nothing was uploaded.')
        return 0

    print()
    failed = upload_all(todo, lambda: connect(settings, context), base, record, record_file)
    print(f'\nUploaded and checked on the live site: {len(todo) - len(failed)} of {len(todo)}')
    if failed:
        print('Not done. Run this again to send only these:')
        for name, why in failed.items():
            print(f'  {name}: {why}')
        return 1
    print('People who already watched a replaced video may see the old one for up to 7 days.')
    return 0


def main():
    parser = argparse.ArgumentParser(description='Upload new and changed guide videos.')
    parser.add_argument('--list', action='store_true', help='only show what would be uploaded')
    parser.add_argument('--only', action='append', metavar='START', help='only files whose name starts with this')
    parser.add_argument('--yes', action='store_true', help='do not ask before uploading')
    args = parser.parse_args()
    try:
        with stay_awake():
            return run(args, read_settings())
    except Stop as problem:
        print(f'\n{problem}')
    except KeyboardInterrupt:
        print('\nStopped. Run this again to send what is left.')
    except (*ftplib.all_errors, OSError) as error:
        print(f'\nCould not reach the server: {error or type(error).__name__}')
    return 1


if __name__ == '__main__':
    sys.exit(main())

"""python -m pytest scripts/videos   (a pretend encrypted server on this PC; never the real host)"""
import argparse
import datetime as dt
import http.server
import ipaddress
import os
import socket
import ssl
import threading
import time

import pytest

import upload_videos as up


def make_certificate(folder):
    x509 = pytest.importorskip('cryptography.x509')
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, 'localhost')])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName('localhost'),
                                                        x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]), False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), True)
            .sign(key, hashes.SHA256()))
    path = folder / 'cert.pem'
    path.write_bytes(cert.public_bytes(serialization.Encoding.PEM) + key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return path


class PretendHost:
    """Just enough of an FTPS server, plus a website showing the same folder."""

    def __init__(self, folder, cert):
        self.folder, self.commands, self.drop_uploads = folder, [], 0
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.tls.load_cert_chain(cert)
        self.listener = socket.create_server(('127.0.0.1', 0))
        threading.Thread(target=self.accept, daemon=True).start()
        host = self

        class Site(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                path = host.folder / self.path.split('?')[0].rsplit('/', 1)[-1]
                if not path.exists():
                    return self.send_error(404)
                body, total, wanted = path.read_bytes(), path.stat().st_size, self.headers.get('Range')
                self.send_response(206 if wanted else 200)
                if wanted:
                    start, end = map(int, wanted.split('=')[1].split('-'))
                    body = body[start:end + 1]
                    self.send_header('Content-Range', f'bytes {start}-{end}/{total}')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.site = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Site)
        threading.Thread(target=self.site.serve_forever, daemon=True).start()
        self.settings = {'VIDEO_FTP_HOST': '127.0.0.1', 'VIDEO_FTP_PORT': str(self.listener.getsockname()[1]),
                         'VIDEO_FTP_USER': 'videos', 'VIDEO_FTP_PASSWORD': 'right',
                         'VIDEO_PUBLIC_BASE': f'http://127.0.0.1:{self.site.server_port}/guide/'}

    def accept(self):
        while True:
            try:
                connection, _ = self.listener.accept()
            except OSError:
                return
            threading.Thread(target=self.serve, args=(connection,), daemon=True).start()

    def modified(self, path):
        return dt.datetime.fromtimestamp(path.stat().st_mtime, dt.timezone.utc).strftime('%Y%m%d%H%M%S')

    def serve(self, conn):
        passive = renaming = None
        conn.sendall(b'220 hi\r\n')
        lines = conn.makefile('rb')

        def say(text):
            conn.sendall(text.encode() + b'\r\n')

        def data():
            return self.tls.wrap_socket(passive.accept()[0], server_side=True)

        while line := lines.readline().decode().strip():
            command, _, value = line.partition(' ')
            self.commands.append(command if command == 'PASS' else line)
            path = self.folder / value
            if command == 'AUTH':
                say('234 go')
                conn = self.tls.wrap_socket(conn, server_side=True)
                lines = conn.makefile('rb')
            elif command == 'USER':
                say('331 password')
            elif command == 'PASS':
                say('230 in' if value == 'right' else '530 no')
            elif command == 'PASV':
                passive = socket.create_server(('127.0.0.1', 0))
                port = passive.getsockname()[1]
                say(f'227 (127,0,0,1,{port >> 8},{port & 255})')
            elif command == 'MLSD':
                say('150 ok')
                with data() as channel:
                    for item in self.folder.iterdir():
                        channel.sendall(f'type=file;size={item.stat().st_size};modify={self.modified(item)}; {item.name}\r\n'.encode())
                    channel.unwrap()
                say('226 done')
            elif command == 'STOR':
                say('150 ok')
                with data() as channel, path.open('wb') as out:
                    if self.drop_uploads:
                        self.drop_uploads -= 1
                        out.write(channel.recv(10))
                        conn.close()
                        return
                    while chunk := channel.recv(65536):
                        out.write(chunk)
                    channel.unwrap()
                say('226 done')
            elif command == 'SIZE':
                say(f'213 {path.stat().st_size}')
            elif command == 'MDTM':
                say(f'213 {self.modified(path)}')
            elif command == 'RNFR':
                renaming = path
                say('350 to?')
            elif command == 'RNTO':
                os.replace(renaming, path)
                say('250 done')
            elif command == 'QUIT':
                say('221 bye')
                return
            else:
                say('200 ok')


@pytest.fixture(scope='module')
def cert(tmp_path_factory):
    return make_certificate(tmp_path_factory.mktemp('cert'))


@pytest.fixture
def world(tmp_path, cert, monkeypatch):
    real_sleep = time.sleep
    monkeypatch.setattr(up.time, 'sleep', lambda seconds: real_sleep(0))
    guide, server = tmp_path / 'guide', tmp_path / 'server'
    guide.mkdir()
    server.mkdir()

    class World:
        host = PretendHost(server, cert)
        trusted = ssl.create_default_context(cafile=str(cert))

        def local(self, name, body, age=3600):
            (guide / name).write_bytes(body)
            os.utime(guide / name, (time.time() - age,) * 2)

        def live(self, name, body):
            (server / name).write_bytes(body)

        def names(self):
            return sorted(p.name for p in server.iterdir())

        def run(self, answer='yes', only=None, list=False, **settings):
            args = argparse.Namespace(list=list, only=only, yes=False)
            return up.run(args, {**self.host.settings, **settings}, guide, tmp_path / 'record.json', tmp_path / 'hold.txt',
                          settings.get('context', self.trusted), lambda question: answer)

        def uploads(self):
            return [c.split()[1] for c in self.host.commands if c.startswith('STOR')]

    world = World()
    world.guide, world.server, world.tmp = guide, server, tmp_path
    world.live('old.en.mp4', b'old video')
    world.local('old.en.mp4', b'old video')
    return world


def test_sends_only_new_and_changed_files(world):
    big = os.urandom(400_000)
    world.local('fees.en.mp4', big)
    world.local('fees.en.vtt', b'WEBVTT new!')
    world.live('fees.en.vtt', b'WEBVTT old!')  # same size, other words
    world.live('only-on-server.ur.mp4', b'keep me')
    assert world.run() == 0
    assert sorted(world.uploads()) == ['fees.en.mp4.part', 'fees.en.vtt.part']
    assert (world.server / 'fees.en.mp4').read_bytes() == big
    assert (world.server / 'fees.en.vtt').read_bytes() == b'WEBVTT new!'
    assert world.names() == ['fees.en.mp4', 'fees.en.vtt', 'old.en.mp4', 'only-on-server.ur.mp4']
    world.host.commands.clear()
    assert world.run() == 0 and world.uploads() == []


def test_same_size_video_with_other_content_is_changed(world):
    world.local('fees.en.mp4', b'a' * 400_000)
    world.live('fees.en.mp4', b'a' * 399_999 + b'b')
    world.run()
    assert world.uploads() == ['fees.en.mp4.part']


@pytest.mark.parametrize('how', [{'list': True}, {'answer': ''}, {'answer': 'no'}])
def test_changes_nothing_without_a_yes(world, how):
    world.local('fees.en.mp4', b'new')
    assert world.run(**how) == 0
    assert world.uploads() == [] and world.names() == ['old.en.mp4']


def test_leaves_out_held_unfinished_and_foreign_files(world):
    (world.tmp / 'hold.txt').write_text('# note\nexams\n')
    world.local('exams.en.mp4', b'x')
    world.local('fees.en.mp4', b'x', age=5)
    world.local('.htaccess', b'x')
    world.local('fees.ur.mp4', b'')
    assert world.run() == 0 and world.uploads() == []


def test_only(world):
    world.local('fees.en.mp4', b'x')
    world.local('exams.en.mp4', b'x')
    world.run(only=['fees'])
    assert world.uploads() == ['fees.en.mp4.part']


def test_dropped_connection_is_retried(world):
    world.local('fees.en.mp4', b'x' * 1000)
    world.host.drop_uploads = 2
    assert world.run() == 0
    assert (world.server / 'fees.en.mp4').read_bytes() == b'x' * 1000


def test_failed_upload_keeps_the_live_video_and_the_next_run_sends_it(world, capsys):
    world.local('fees.en.mp4', b'x' * 1000)
    world.live('fees.en.mp4', b'live one')
    world.host.drop_uploads = 3
    assert world.run() == 1
    assert (world.server / 'fees.en.mp4').read_bytes() == b'live one'
    assert 'Run this again' in capsys.readouterr().out
    assert world.run() == 0
    assert (world.server / 'fees.en.mp4').read_bytes() == b'x' * 1000


def test_stops_when_the_folder_is_wrong(world):
    (world.server / 'old.en.mp4').unlink()
    with pytest.raises(up.Stop, match='wrong folder'):
        world.run()
    assert world.uploads() == []


def test_wrong_password_is_never_shown(world):
    with pytest.raises(up.Stop) as problem:
        world.run(VIDEO_FTP_PASSWORD='secret-one')
    assert 'refused the login' in str(problem.value) and 'secret-one' not in str(problem.value)


def test_password_is_not_sent_to_a_server_with_an_unknown_certificate(world):
    with pytest.raises(ssl.SSLError):
        world.run(context=ssl.create_default_context())
    assert 'PASS' not in world.host.commands


def test_settings_file(tmp_path):
    path = tmp_path / '.env'
    path.write_text('VIDEO_FTP_HOST=h\nVIDEO_FTP_USER=u\nVIDEO_FTP_PASSWORD=a=b#c')
    assert up.read_settings(path)['VIDEO_FTP_PASSWORD'] == 'a=b#c'
    path.write_text('VIDEO_FTP_HOST=h')
    with pytest.raises(up.Stop, match='VIDEO_FTP_USER is empty'):
        up.read_settings(path)

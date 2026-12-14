import base64
import json
import mimetypes
import os
import shutil
import subprocess
import tempfile
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from framewheel.comfy import ComfyGenerator
from framewheel.project import Project

ROOT = Path(__file__).resolve().parent
project = Project()


class Handler(BaseHTTPRequestHandler):
    def respond(self, status, data, content_type='application/json; charset=utf-8'):
        raw = json.dumps(data, ensure_ascii=False).encode() if content_type.startswith('application/json') else data
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(raw)

    def send_file(self, path):
        size = path.stat().st_size
        start, end = 0, size - 1
        status = 200
        range_header = self.headers.get('Range', '')
        if range_header.startswith('bytes='):
            first, _, last = range_header[6:].partition('-')
            if first:
                start = int(first)
                end = min(int(last), end) if last else end
            else:
                start = max(0, size - int(last))
            if start > end or start >= size:
                self.send_response(416); self.send_header('Content-Range', f'bytes */{size}'); self.end_headers(); return
            status = 206
        self.send_response(status)
        self.send_header('Content-Type', mimetypes.guess_type(path.name)[0] or 'application/octet-stream')
        self.send_header('Content-Length', str(end - start + 1))
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Cache-Control', 'no-store')
        if status == 206: self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        self.end_headers()
        with open(path, 'rb') as f:
            f.seek(start)
            remaining = end - start + 1
            while remaining:
                chunk = f.read(min(1024 * 1024, remaining))
                if not chunk: break
                self.wfile.write(chunk); remaining -= len(chunk)

    def do_GET(self):
        try:
            url = urllib.parse.urlparse(self.path)
            if url.path == '/api/state':
                self.respond(200, project.state()); return
            if url.path == '/api/file':
                project.require()
                rel = urllib.parse.parse_qs(url.query).get('path', [''])[0]
                self.send_file(project.file(rel)); return
            files = {'/': 'index.html', '/style.css': 'style.css', '/app.js': 'app.js'}
            if url.path not in files: self.respond(404, {'error': 'Not found'}); return
            self.send_file(ROOT / 'static' / files[url.path])
        except (OSError, ValueError, KeyError) as error:
            self.respond(400, {'error': str(error)})

    def do_POST(self):
        try:
            origin = self.headers.get('Origin')
            host = self.headers.get('Host', '')
            if host not in ('127.0.0.1:8765', 'localhost:8765'):
                self.respond(403, {'error': 'Invalid server address.'}); return
            if origin and urllib.parse.urlparse(origin).netloc != host:
                self.respond(403, {'error': 'Invalid request origin.'}); return
            length = int(self.headers.get('Content-Length', 0))
            if length > 40 * 1024 * 1024: raise ValueError('File is too large.')
            data = json.loads(self.rfile.read(length) or b'{}')
            path = urllib.parse.urlparse(self.path).path
            if path == '/api/pick-folder':
                if not shutil.which('zenity'): raise ValueError('Folder picker is unavailable. Enter the path manually.')
                picked = subprocess.run(['zenity', '--file-selection', '--directory', '--title=Choose a folder'], capture_output=True, text=True)
                self.respond(200, {'path': picked.stdout.strip() if picked.returncode == 0 else ''}); return
            if path == '/api/project/create': project.create(data['path'])
            elif path == '/api/project/open': project.open(data['path'])
            elif path == '/api/import': project.import_folder(data['path'])
            elif path == '/api/settings': project.update_settings(data)
            elif path == '/api/variant/add': project.add_variant(data.get('source'))
            elif path == '/api/variant/update': project.update_variant(data['id'], data['values'])
            elif path == '/api/variant/delete': project.delete_variant(data['id'])
            elif path == '/api/column': project.columns(data['action'], data['index'], data.get('variant'))
            elif path in ('/api/generate', '/api/variant/regenerate', '/api/loop/decode'):
                project.require()
                settings = project.data['settings']
                generator = ComfyGenerator(settings['comfy_url'], settings['comfy_path'], ROOT / 'templates' / 'ltx25_api.json')
                if path == '/api/loop/decode':
                    project.start_loop_decode(generator)
                elif path == '/api/variant/regenerate':
                    project.start_generation(generator, data['column'], data['id'])
                else:
                    project.start_generation(generator)
            elif path == '/api/assemble': project.start_montage()
            elif path == '/api/upload':
                project.require()
                suffix = Path(data['name']).suffix.lower()
                if suffix not in ('.png','.jpg','.jpeg','.webp','.bmp'): raise ValueError('Choose an image file.')
                content = base64.b64decode(data['data'], validate=True)
                with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as f:
                    f.write(content); temp_path = f.name
                try:
                    project.update_variant(data['id'], {data['field']: temp_path, data['field'] + '_name': Path(data['name']).name})
                finally:
                    os.unlink(temp_path)
            else: self.respond(404, {'error': 'Not found'}); return
            self.respond(200, project.state())
        except (ValueError, KeyError, OSError, RuntimeError) as error:
            self.respond(400, {'error': str(error)})


def main():
    server = ThreadingHTTPServer(('127.0.0.1', 8765), Handler)
    print('PavReel: http://127.0.0.1:8765', flush=True)
    if os.environ.get('FRAMEWHEEL_NO_BROWSER') != '1':
        threading.Timer(0.7, lambda: webbrowser.open('http://127.0.0.1:8765')).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()

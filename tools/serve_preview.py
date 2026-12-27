"""Serves a preview folder on this computer only: python tools/serve_preview.py <folder> <port>
Like python -m http.server, but takes a phone's many connections at once and answers "bytes from here", so videos can be jumped about in."""
import functools, os, re, sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, '.js': 'text/javascript', '.woff': 'font/woff', '.webp': 'image/webp',
                      '.apk': 'application/vnd.android.package-archive', '.mp4': 'video/mp4'}
    left = None

    def log_message(self, *a): pass

    def end_headers(self):
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Cache-Control', 'no-cache')
        super().end_headers()

    def send_head(self):
        self.left = None
        m = re.fullmatch(r'bytes=(\d*)-(\d*)', self.headers.get('Range', ''))
        path = self.translate_path(self.path)
        if not m or not any(m.groups()) or not os.path.isfile(path): return super().send_head()
        size = os.path.getsize(path)
        first, last = m.groups()
        start = int(first) if first else max(0, size - int(last))
        end = min(int(last), size - 1) if first and last else size - 1
        if start > end:
            self.send_response(416); self.send_header('Content-Range', f'bytes */{size}'); self.send_header('Content-Length', '0'); self.end_headers()
            return None
        f = open(path, 'rb'); f.seek(start); self.left = end - start + 1
        self.send_response(206)
        self.send_header('Content-Type', self.guess_type(path))
        self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        self.send_header('Content-Length', str(self.left))
        self.end_headers()
        return f

    def copyfile(self, source, out):
        try:
            if self.left is None: return super().copyfile(source, out)
            while self.left > 0 and (part := source.read(min(262144, self.left))):
                out.write(part); self.left -= len(part)
        except ConnectionError: pass                # the browser stopped listening, as it does when a video is skipped


class Server(ThreadingHTTPServer):
    request_queue_size = 128
    allow_reuse_address = False                     # never share a port with an older server
    daemon_threads = True


Server(('127.0.0.1', int(sys.argv[2])), functools.partial(Handler, directory=sys.argv[1])).serve_forever()

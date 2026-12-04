from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
import sqlite3
import re
import webbrowser
from threading import Timer

BASE = Path(__file__).resolve().parent
MBTILES = BASE / "kermanshah.mbtiles"

class MapHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(BASE), **kwargs)

    def do_GET(self):
        path = urlparse(self.path).path
        match = re.fullmatch(r"/tiles/(\d+)/(\d+)/(\d+)\.pbf", path)

        if not match:
            return super().do_GET()

        z, x, y = map(int, match.groups())

        if z > 14 or x >= 2**z or y >= 2**z:
            self.send_error(404, "Tile outside available range")
            return

        tms_y = (2**z - 1) - y

        with sqlite3.connect(MBTILES) as db:
            row = db.execute(
                "SELECT tile_data FROM tiles "
                "WHERE zoom_level=? AND tile_column=? AND tile_row=?",
                (z, x, tms_y)
            ).fetchone()

        if row is None:
            self.send_error(404, "Tile not found")
            return

        data = row[0]

        self.send_response(200)
        self.send_header("Content-Type", "application/x-protobuf")
        self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "public, max-age=86400")
        self.end_headers()
        self.wfile.write(data)

print("Kermanshah offline map server")
url = "http://127.0.0.1:8000/index.html"
print("Open: " + url)
Timer(1.5, lambda: webbrowser.open(url)).start()
ThreadingHTTPServer(("127.0.0.1", 8000), MapHandler).serve_forever()

"""Local mock of the Sentinel Hub Process API for testing download robustness.

Each request pops the next scripted behaviour from a queue, so a test can say
e.g. ["truncate", "503", "ok"] and verify the client recovers.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer as HTTPServer

import numpy as np
import rasterio
from rasterio.transform import from_origin


def make_tiff_bytes(width=64, height=48, count=6, epsg=32643, scl=4):
    import tempfile, os
    path = tempfile.mktemp(suffix=".tif")
    data = np.random.rand(count, height, width).astype("float32")
    if count == 6:
        data[4] = scl      # SCL
        data[5] = 1.0      # dataMask
    with rasterio.open(
        path, "w", driver="GTiff", width=width, height=height, count=count,
        dtype="float32", crs=f"EPSG:{epsg}",
        transform=from_origin(400000, 2200000, 10, 10),
        tiled=True, blockxsize=16, blockysize=16,
    ) as dst:
        dst.write(data)
    with open(path, "rb") as f:
        raw = f.read()
    os.remove(path)
    return raw


class State:
    script = []
    seen = []
    tiff = b""
    auth_headers = []


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        self.rfile.read(n)
        State.auth_headers.append(self.headers.get("Authorization"))
        mode = State.script.pop(0) if State.script else "ok"
        State.seen.append(mode)
        t = State.tiff

        if mode in ("503", "429", "500", "502", "504"):
            body = b'{"error":"temporary"}'
            self.send_response(int(mode))
            if mode == "429":
                self.send_header("Retry-After", "1")
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif mode == "400":
            body = b'{"error":"bad request"}'
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif mode == "401":
            body = b'{"error":"expired"}'
            self.send_response(401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif mode == "truncate_chunked":
            # Chunked transfer that dies mid-stream -> ChunkedEncodingError
            self.send_response(200)
            self.send_header("Content-Type", "image/tiff")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            half = t[: len(t) // 2]
            self.wfile.write(f"{len(half):x}\r\n".encode() + half + b"\r\n")
            self.wfile.flush()
            self.close_connection = True
            self.connection.shutdown(2)
        elif mode == "truncate_cl":
            # Content-Length promises more than is sent
            self.send_response(200)
            self.send_header("Content-Type", "image/tiff")
            self.send_header("Content-Length", str(len(t)))
            self.end_headers()
            self.wfile.write(t[: len(t) // 2])
            self.wfile.flush()
            self.close_connection = True
            self.connection.shutdown(2)
        elif mode == "truncate_clean_chunked":
            # Chunked stream that ENDS CLEANLY but is short (worst case)
            half = t[: len(t) // 2]
            self.send_response(200)
            self.send_header("Content-Type", "image/tiff")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            self.wfile.write(f"{len(half):x}\r\n".encode() + half + b"\r\n0\r\n\r\n")
        elif mode == "json200":
            body = b'{"msg":"not a tiff"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif mode == "garbage_tiff_ct":
            body = b"this is definitely not a tiff file at all"
            self.send_response(200)
            self.send_header("Content-Type", "image/tiff")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif mode == "wrong_bands":
            body = make_tiff_bytes(count=3)
            self.send_response(200)
            self.send_header("Content-Type", "image/tiff")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif mode == "wrong_crs":
            body = make_tiff_bytes(epsg=4326)
            self.send_response(200)
            self.send_header("Content-Type", "image/tiff")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:  # ok
            self.send_response(200)
            self.send_header("Content-Type", "image/tiff")
            self.send_header("Content-Length", str(len(t)))
            self.end_headers()
            self.wfile.write(t)


def start(port=0):
    State.tiff = make_tiff_bytes()
    srv = HTTPServer(("127.0.0.1", port), Handler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"

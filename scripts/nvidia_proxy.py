#!/usr/bin/env python3
"""NVIDIA API reverse proxy — strips `thinking` field, forwards to integrate.api.nvidia.com."""

import json
import os
import sys
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.request import Request, urlopen, ProxyHandler, build_opener, install_opener
from urllib.error import HTTPError, URLError
from dotenv import load_dotenv

# Bypass system proxy for upstream requests (use DIRECT connection)
install_opener(build_opener(ProxyHandler({})))

load_dotenv()

NVIDIA_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
HOST = "127.0.0.1"
PORT = 18000
TIMEOUT = 300
MAX_BODY_SIZE = 10 * 1024 * 1024
def get_default_api_key():
    return os.environ.get("NVIDIA_API_KEY", "")

HOP_BY_HOP = frozenset({
    "host", "content-length", "transfer-encoding", "connection",
    "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailers", "upgrade", "proxy-connection"
})


class NVIDIAProxyHandler(BaseHTTPRequestHandler):
    """Reverse-proxy handler that strips `thinking` from payloads."""

    # ---- HTTP verb handlers ---------------------------------------------------

    def do_OPTIONS(self):
        self.send_response(204)
        self._set_cors()
        self.end_headers()

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self._send_error(404, {"error": {"message": "Not Found", "type": "proxy_error"}})
            return

        body = self._read_body()
        if body is None:
            return

        body, is_stream = self._strip_thinking(body)
        headers, has_auth = self._build_upstream_headers()

        if not has_auth and not get_default_api_key():
            self._send_error(401, {
                "error": {
                    "message": "No API key available — provide Authorization header or set NVIDIA_API_KEY",
                    "type": "proxy_error"
                }
            })
            return

        upstream = self._forward(body, headers, has_auth)
        if upstream is None:
            return

        self._relay(upstream, is_stream)

    # ---- internal -------------------------------------------------------------

    def _read_body(self):
        content_length = int(self.headers.get("Content-Length", 0))
        if content_length > MAX_BODY_SIZE:
            self._send_error(413, {"error": {"message": "Request too large", "type": "proxy_error"}})
            return None
        return self.rfile.read(content_length) if content_length else b""

    @staticmethod
    def _strip_thinking(raw):
        try:
            data = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            return raw, False

        for key in ("thinking", "think"):
            data.pop(key, None)

        return json.dumps(data).encode(), bool(data.get("stream", False))

    def _build_upstream_headers(self):
        headers = {}
        has_auth = False
        for key, value in self.headers.items():
            if key.lower() in HOP_BY_HOP:
                continue
            headers[key] = value
            if key.lower() == "authorization":
                has_auth = True
        if not has_auth and get_default_api_key():
            headers["Authorization"] = f"Bearer {get_default_api_key()}"
        return headers, has_auth

    def _forward(self, body, headers, has_auth):
        req = Request(NVIDIA_URL, data=body, headers=headers, method="POST")
        try:
            return urlopen(req, timeout=TIMEOUT)
        except HTTPError as exc:
            err_body = exc.read().decode(errors="replace")
            try:
                err_data = json.loads(err_body)
            except json.JSONDecodeError:
                err_data = {"error": {"message": err_body, "type": "upstream_error", "code": exc.code}}
            self._send_error(exc.code, err_data)
        except URLError as exc:
            self._send_error(502, {
                "error": {"message": f"Upstream connection failed: {exc.reason}", "type": "proxy_error"}
            })
        return None

    def _relay(self, upstream, is_stream):
        status = upstream.status
        relay_headers = []
        for key, value in upstream.headers.items():
            if key.lower() in HOP_BY_HOP:
                continue
            if is_stream and key.lower() in ("transfer-encoding", "content-length"):
                continue
            relay_headers.append((key, value))

        if is_stream:
            self.close_connection = True
        else:
            data = upstream.read()
            if not any(k.lower() == "content-length" for k, _ in relay_headers):
                relay_headers.append(("Content-Length", str(len(data))))

        self.send_response(status)
        self._set_cors()
        for key, value in relay_headers:
            self.send_header(key, value)
        self.end_headers()

        if is_stream:
            self._stream_response(upstream)
        else:
            self.wfile.write(data)

    def _stream_response(self, upstream):
        try:
            while True:
                chunk = upstream.read(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
        except Exception as exc:
            sys.stderr.write(f"[NVIDIA Proxy] Stream error: {exc}\n")

    def _set_cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")

    def _send_error(self, code, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self._set_cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        sys.stderr.write(f"[NVIDIA Proxy] {args[0]} {args[1]} {args[2]}\n")

    def version_string(self):
        return "nginx/1.27.0"


def main():
    server = HTTPServer((HOST, PORT), NVIDIAProxyHandler)
    print(f"NVIDIA Reverse Proxy  →  {NVIDIA_URL}")
    print(f"Listening on            http://{HOST}:{PORT}/v1/chat/completions")
    if get_default_api_key():
        print("API key               取自 NVIDIA_API_KEY 环境变量")
    else:
        print("API key               取自请求 Authorization 头")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
        server.server_close()


if __name__ == "__main__":
    main()

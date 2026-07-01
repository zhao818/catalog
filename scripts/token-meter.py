#!/usr/bin/env python3
"""Token Meter - Lightweight HTTP proxy between Claude Code and DeepSeek.
Transparently forwards requests to api.deepseek.com/anthropic, counts tokens
from responses, and logs usage to token-usage.jsonl.
"""

import asyncio
import httpx
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

# --- Config ---
LISTEN_HOST = "127.0.0.1"
LISTEN_PORT = 8789
TARGET_BASE = "https://api.deepseek.com/anthropic"
LOG_PATH = Path(os.environ.get("TOKEN_METER_LOG", "C:/Users/zhaot/token-usage.jsonl"))
MAX_BODY_SIZE = 10 * 1024 * 1024  # 10 MB max body

# --- Clear proxy env vars so outbound requests reach api.deepseek.com directly ---
PROXY_VARS = {
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
    "http_proxy", "https_proxy", "all_proxy", "no_proxy",
}
for key in list(os.environ):
    if key in PROXY_VARS:
        del os.environ[key]


# ============================================================
#  Logging helpers
# ============================================================

# DeepSeek API pricing (USD per 1M tokens)
PRICING = {
    "deepseek-chat":       (0.27, 1.10),   # v3
    "deepseek-reasoner":   (0.55, 2.19),   # r1
    "deepseek-v4-pro":     (0.27, 1.10),
    "deepseek-v4-flash":   (0.14, 0.28),
    "deepseek-v4":         (0.27, 1.10),
    "deepseek-v3":         (0.27, 1.10),
}
CACHE_READ_RATIO = 0.10  # cache read = 10% of input price

def _calc_cost(model: str, entry: dict) -> float:
    """Calculate cost from token counts and model pricing."""
    inp_price, out_price = PRICING.get(model, (0.27, 1.10))
    it = entry.get("input_tokens", 0) or 0
    ot = entry.get("output_tokens", 0) or 0
    cr = entry.get("cache_read_input_tokens", 0) or 0
    cc = entry.get("cache_creation_input_tokens", 0) or 0
    # cache hit: 90% discount, cache write: same as input
    fresh_input = max(0, it - cr)
    cost = (fresh_input / 1_000_000) * inp_price \
         + (cr / 1_000_000) * inp_price * CACHE_READ_RATIO \
         + (cc / 1_000_000) * inp_price \
         + (ot / 1_000_000) * out_price
    return cost

def log_usage(entry: dict) -> None:
    """Append one usage record as JSONL."""
    entry["timestamp"] = datetime.now(timezone.utc).isoformat()
    with open(LOG_PATH, "a", encoding="utf-8") as fp:
        fp.write(json.dumps(entry, ensure_ascii=False) + "\n")


def print_totals() -> None:
    """Scan the log file and print running token totals."""
    if not LOG_PATH.exists():
        return
    total_in = 0
    total_out = 0
    count = 0
    with open(LOG_PATH, "r", encoding="utf-8") as fp:
        for line in fp:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                total_in += rec.get("input_tokens", 0) or 0
                total_out += rec.get("output_tokens", 0) or 0
                count += 1
            except json.JSONDecodeError:
                pass
    print(f"[token-meter] TOTAL after {count} requests: "
          f"{total_in:,} input | {total_out:,} output tokens")


# ============================================================
#  HTTP request reader (lightweight, no external deps)
# ============================================================


async def read_chunked_body(reader: asyncio.StreamReader) -> bytes:
    """Read an HTTP chunked transfer-encoded body."""
    body_chunks = []
    total = 0
    while True:
        line = await reader.readline()
        line = line.strip()
        if not line:
            continue
        try:
            chunk_size = int(line, 16)
        except ValueError:
            raise ValueError(f"Invalid chunk size: {line!r}")
        if chunk_size == 0:
            await reader.readline()  # trailing CRLF
            break
        chunk = await reader.readexactly(chunk_size)
        body_chunks.append(chunk)
        await reader.readline()  # CRLF after chunk
        total += chunk_size
        if total > MAX_BODY_SIZE:
            raise ValueError("Chunked body exceeds limit")
    return b"".join(body_chunks)

async def read_http_request(reader: asyncio.StreamReader) -> dict:
    """Parse an HTTP/1.x request from the client stream."""
    # --- Request line ---
    request_line = await reader.readline()
    if not request_line:
        raise ConnectionError("Empty request")
    request_line = request_line.decode("utf-8", errors="replace").strip()
    parts = request_line.split(" ", 2)
    if len(parts) < 2:
        raise ValueError(f"Malformed request line: {request_line!r}")
    method, raw_path = parts[0], parts[1]

    # --- Headers ---
    headers = {}
    while True:
        line = await reader.readline()
        if not line or line == b"\r\n":
            break
        line = line.decode("utf-8", errors="replace").strip()
        if ":" in line:
            key, value = line.split(":", 1)
            headers[key.strip().lower()] = value.strip()

    # --- Body ---
    body = b""
    cl = int(headers.get("content-length", 0))
    te = headers.get("transfer-encoding", "").lower()
    if cl > 0:
        if cl > MAX_BODY_SIZE:
            raise ValueError(f"Content-Length {cl} exceeds limit")
        body = await reader.readexactly(cl)
    elif te == "chunked":
        body = await read_chunked_body(reader)

    return {"method": method, "path": raw_path, "headers": headers, "body": body}


# ============================================================
#  SSE event parser (for streaming token info)
# ============================================================

def parse_sse_data(data_str: str) -> dict | None:
    """Parse an SSE ``data:`` line.  Return a dict with token fields
    if the event carries usage information, else None."""
    try:
        evt = json.loads(data_str)
    except json.JSONDecodeError:
        return None

    etype = evt.get("type", "")

    if etype == "message_start":
        msg = evt.get("message", {})
        usage = msg.get("usage", {})
        result = {}
        for field in ("input_tokens", "cache_read_input_tokens",
                      "cache_creation_input_tokens"):
            if field in usage:
                result[field] = usage[field]
        if "model" in msg:
            result["model"] = msg["model"]
        return result if result else None

    if etype == "message_delta":
        usage = evt.get("usage", {})
        if "output_tokens" in usage:
            return {"output_tokens": usage["output_tokens"]}

    return None


def extract_debug_info(response_headers: httpx.Headers) -> str | None:
    """Pull X-DeepSeek-Debug-Info from response headers."""
    return response_headers.get("x-deepseek-debug-info")


# ============================================================
#  Forwarding helpers
# ============================================================

def build_target_url(raw_path: str) -> str:
    """Resolve the full target URL.  Handles both proxy-style
    (absolute URL) and base-URL-override (relative path) modes."""
    if raw_path.startswith("http://") or raw_path.startswith("https://"):
        return raw_path  # absolute proxy URL
    return f"{TARGET_BASE}{raw_path}"


def clean_forward_headers(headers: dict) -> dict:
    """Return a copy of *headers* suitable for forwarding.
    Strips hop-by-hop headers and sets the correct Host."""
    hop_by_hop = {"transfer-encoding", "connection", "keep-alive",
                  "proxy-connection", "proxy-authenticate",
                  "proxy-authorization", "te", "trailer", "upgrade",
                  "content-length"}  # httpx sets its own from body bytes
    fwd = {k: v for k, v in headers.items()
           if k.lower() not in hop_by_hop and k.lower() != "host"}
    fwd["host"] = "api.deepseek.com"
    fwd["x-deepseek-debug"] = "true"
    return fwd


async def send_response_line(writer: asyncio.StreamWriter,
                             status: int, phrase: str = "OK") -> None:
    writer.write(f"HTTP/1.1 {status} {phrase}\r\n".encode())


def is_streaming(body: bytes) -> bool:
    """Check if the request body has ``"stream": true``."""
    if not body:
        return False
    try:
        return bool(json.loads(body).get("stream"))
    except json.JSONDecodeError:
        return False


# ============================================================
#  Non-streaming forwarder
# ============================================================

async def forward_regular(client: httpx.AsyncClient, method: str, url: str,
                          headers: dict, body: bytes,
                          writer: asyncio.StreamWriter) -> None:
    """Forward a non-streaming request.  Parse the JSON response
    body for token usage."""
    fwd_headers = clean_forward_headers(headers)


    resp = await client.request(method, url, headers=fwd_headers, content=body)

    debug_info = extract_debug_info(resp.headers)
    resp_body = resp.content

    # --- Send response back ---
    await send_response_line(writer, resp.status_code, resp.reason_phrase or "OK")
    for key, value in resp.headers.items():
        if key.lower() == "transfer-encoding":
            continue
        writer.write(f"{key}: {value}\r\n".encode())
    writer.write(b"\r\n")
    writer.write(resp_body)
    await writer.drain()

    # --- Extract token usage ---
    try:
        data = json.loads(resp_body)
    except json.JSONDecodeError:
        return  # not a JSON body; nothing to count

    usage = data.get("usage", {})
    if not usage:
        return

    entry = {
        "model": data.get("model", "unknown"),
        "input_tokens": usage.get("input_tokens", 0),
        "output_tokens": usage.get("output_tokens", 0),
    }
    for field in ("cache_read_input_tokens", "cache_creation_input_tokens"):
        if field in usage:
            entry[field] = usage[field]
    if debug_info:
        entry["debug_info"] = debug_info
    entry["cost_usd"] = round(_calc_cost(entry["model"], entry), 8)

    log_usage(entry)
    print(f"[token-meter] {entry['model']}  "
          f"in:{entry['input_tokens']:,}  out:{entry['output_tokens']:,}  "
          f"${entry['cost_usd']:.6f}")
    print_totals()


# ============================================================
#  Streaming forwarder
# ============================================================

async def forward_streaming(client: httpx.AsyncClient, method: str, url: str,
                            headers: dict, body: bytes,
                            writer: asyncio.StreamWriter) -> None:
    """Forward a streaming request.  Parse SSE events in-flight
    to extract token counts."""
    fwd_headers = clean_forward_headers(headers)
    token_info: dict = {}
    debug_info: str | None = None

    async with client.stream(method, url, headers=fwd_headers,
                             content=body) as resp:
        # --- Send response status + headers ---
        await send_response_line(writer, resp.status_code,
                                 resp.reason_phrase or "OK")
        debug_info = extract_debug_info(resp.headers)
        for key, value in resp.headers.items():
            if key.lower() == "transfer-encoding":
                continue
            writer.write(f"{key}: {value}\r\n".encode())
        writer.write(b"\r\n")
        await writer.drain()

        # --- Stream body chunks while parsing SSE events ---
        buffer = b""
        async for chunk in resp.aiter_bytes():
            # Forward immediately
            writer.write(chunk)
            await writer.drain()

            # Parse SSE lines
            buffer += chunk
            while b"\n" in buffer:
                nl = buffer.index(b"\n")
                line = buffer[:nl].rstrip(b"\r")
                buffer = buffer[nl + 1:]

                if line.startswith(b"data: "):
                    parsed = parse_sse_data(
                        line[6:].decode("utf-8", errors="replace"))
                    if parsed:
                        token_info.update(parsed)

    # --- Log ---
    if not token_info:
        return
    entry = {
        "model": token_info.get("model", "unknown"),
        "input_tokens": token_info.get("input_tokens", 0),
        "output_tokens": token_info.get("output_tokens", 0),
    }
    for field in ("cache_read_input_tokens", "cache_creation_input_tokens"):
        if field in token_info:
            entry[field] = token_info[field]
    if debug_info:
        entry["debug_info"] = debug_info
    entry["cost_usd"] = round(_calc_cost(entry["model"], entry), 8)
    log_usage(entry)
    print(f"[token-meter] {entry['model']}  "
          f"in:{entry['input_tokens']:,}  out:{entry['output_tokens']:,}  "
          f"${entry['cost_usd']:.6f}")
    print_totals()


# ============================================================
#  Connection handler
# ============================================================

async def handle(reader: asyncio.StreamReader,
                 writer: asyncio.StreamWriter) -> None:
    """Handle one TCP connection."""
    peer = writer.get_extra_info("peername")
    try:
        req = await read_http_request(reader)
    except (ConnectionError, ValueError, asyncio.IncompleteReadError):
        # Empty or malformed request (e.g. health-check probe) — silently close
        try:
            writer.close()
        except Exception:
            pass
        return

    # --- Health-check endpoint (handled locally, no upstream forwarding) ---
    if req["path"] in ("/health", "/health/"):
        body = b'{"status":"ok"}'
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                     b"Content-Length: " + str(len(body)).encode() + b"\r\n"
                     b"Cache-Control: no-cache\r\nConnection: close\r\n\r\n" + body)
        await writer.drain()
        writer.close()
        return

    method = req["method"]
    url = build_target_url(req["path"])
    streaming = is_streaming(req["body"])

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(300.0, connect=10.0)
    ) as client:
        try:
            if streaming:
                await forward_streaming(client, method, url,
                                        req["headers"], req["body"], writer)
            else:
                await forward_regular(client, method, url,
                                      req["headers"], req["body"], writer)
        except Exception as e:
            print(f"[token-meter] upstream error {method} {url}: {e}")
            try:
                await send_response_line(writer, 502, "Bad Gateway")
                writer.write(b"Content-Length: 0\r\n\r\n")
                await writer.drain()
            except Exception:
                pass
    try:
        writer.close()
    except Exception:
        pass


# ============================================================
#  Main
# ============================================================

async def main() -> None:
    server = await asyncio.start_server(handle, LISTEN_HOST, LISTEN_PORT)
    addr = server.sockets[0].getsockname()
    print(f"[token-meter] listening on {addr[0]}:{addr[1]}")
    print(f"[token-meter] forwarding to {TARGET_BASE}")
    print(f"[token-meter] logging to {LOG_PATH}")
    print(f"[token-meter] X-DeepSeek-Debug header will be added to all requests")
    print_totals()

    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())

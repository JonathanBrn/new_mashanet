"""IIS FastCGI gateway for the loopback FastAPI process."""

import base64
import http.client
import os
import re
from pathlib import Path
from urllib.parse import quote, quote_from_bytes, urlsplit

METHODS = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
AUTH_TYPES = {"negotiate", "kerberos", "ntlm"}
MAX_BODY = 100 * 1024 * 1024
SECRET_FORMAT = re.compile(r"[0-9a-f]{64}", re.ASCII)
REQUEST_HEADERS = ("Accept", "Content-Type", "Range", "If-Range", "If-None-Match", "If-Modified-Since")
RESPONSE_HEADERS = {
    "accept-ranges", "cache-control", "content-disposition", "content-encoding",
    "content-length", "content-range", "content-type", "etag", "last-modified", "location", "vary",
    "x-content-type-options", "x-frame-options",
}


def error(start_response, status, message, extra_headers=()):
    body = message.encode("ascii")
    start_response(status, [
        ("Content-Type", "text/plain; charset=us-ascii"),
        ("Content-Length", str(len(body))),
        ("Cache-Control", "no-store"),
        *extra_headers,
    ])
    return [body]


def origin_header(url):
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc or parts.username is not None:
        return None
    return f"{parts.scheme}://{parts.netloc.lower()}"


def request_target(environ):
    raw_url = environ.get("UNENCODED_URL")
    if raw_url:
        path = quote(raw_url.partition("?")[0], safe="/%:@!$&'()*+,;=-._~")
    else:
        wsgi_path = environ.get("wsgi.path_info")
        if isinstance(wsgi_path, bytes):
            path = quote_from_bytes(wsgi_path, safe="/:@!$&'()*+,;=-._~")
        else:
            path = quote_from_bytes(
                environ.get("PATH_INFO", "/").encode("latin-1"), safe="/:@!$&'()*+,;=-._~"
            )
    if not path.startswith("/") or path.startswith("//"):
        raise ValueError("Invalid request path")
    query = quote(environ.get("QUERY_STRING", ""), safe="%&=+;,:/?@!$'()*-._~[]")
    return path + ("?" + query if query else "")


class ResponseBody:
    def __init__(self, connection, response):
        self.connection = connection
        self.response = response

    def __iter__(self):
        return iter(lambda: self.response.read(65536), b"")

    def close(self):
        self.response.close()
        self.connection.close()


def application(environ, start_response):
    method = environ["REQUEST_METHOD"]
    if method not in METHODS:
        return error(start_response, "405 Method Not Allowed", "Method not allowed",
                     [("Allow", ", ".join(METHODS))])
    if "HTTP_X_ORIGINAL_URL" in environ:
        # wfastcgi can otherwise replace PATH_INFO with this request header.
        return error(start_response, "400 Bad Request", "Unexpected request header")

    identity = environ.get("LOGON_USER") or environ.get("REMOTE_USER")
    auth_type = environ.get("AUTH_TYPE", "").lower()
    if not identity or auth_type not in AUTH_TYPES:
        return error(start_response, "403 Forbidden", "Windows authentication is required")

    origin = os.environ.get("IIS_PUBLIC_ORIGIN", "")
    try:
        if origin_header(origin) != origin or not origin:
            raise ValueError("Invalid public origin")
        secret_file = Path(os.environ["IIS_PROXY_SECRET_FILE"])
        with secret_file.open("r", encoding="ascii") as handle:
            key = handle.read(128).strip()
        if not SECRET_FORMAT.fullmatch(key):
            raise ValueError("Invalid gateway key")
    except (KeyError, OSError, ValueError):
        return error(start_response, "503 Service Unavailable", "IIS gateway configuration unavailable")

    host = urlsplit(origin).netloc
    if environ.get("HTTP_HOST", "").lower() != host:
        return error(start_response, "400 Bad Request", "Unexpected request host")
    if method not in SAFE_METHODS:
        request_origin = environ.get("HTTP_ORIGIN")
        referer = environ.get("HTTP_REFERER", "")
        try:
            same_origin = request_origin == origin if request_origin else origin_header(referer) == origin
        except ValueError:
            same_origin = False
        if not same_origin or environ.get("HTTP_SEC_FETCH_SITE") == "cross-site":
            return error(start_response, "403 Forbidden", "Unexpected request origin")

    try:
        target = request_target(environ)
        length = environ.get("CONTENT_LENGTH") or "0"
        if not length.isascii() or not length.isdecimal():
            raise ValueError("Invalid content length")
        body_length = int(length)
    except ValueError:
        return error(start_response, "400 Bad Request", "Invalid request")
    if body_length > MAX_BODY:
        return error(start_response, "413 Content Too Large", "Request body too large")

    headers = {
        "Host": host,
        "Connection": "close",
        "Content-Length": str(body_length),
        "X-Portal-Gateway-Key": key,
        "X-Portal-Windows-Account": base64.b64encode(identity.encode("utf-8")).decode("ascii"),
    }
    for name in REQUEST_HEADERS:
        env_name = name.upper().replace("-", "_")
        if name != "Content-Type":
            env_name = "HTTP_" + env_name
        if environ.get(env_name):
            headers[name] = environ[env_name]

    connection = http.client.HTTPConnection("127.0.0.1", 8000, timeout=60)
    try:
        body = environ["wsgi.input"] if body_length else None
        connection.request(method, target, body=body, headers=headers)
        upstream = connection.getresponse()
    except (OSError, http.client.HTTPException, ValueError):
        connection.close()
        return error(start_response, "502 Bad Gateway", "Backend unavailable")

    response = ResponseBody(connection, upstream)
    try:
        upstream_headers = []
        api_request = target == "/api" or target.startswith("/api/") or target.startswith("/api?")
        for name, value in upstream.getheaders():
            header = name.lower()
            if header not in RESPONSE_HEADERS or (api_request and header == "cache-control"):
                continue
            if header == "location" and value.startswith(f"http://{host}/"):
                value = origin + value[len(f"http://{host}"):]
            upstream_headers.append((name, value))
        if api_request:
            upstream_headers.append(("Cache-Control", "private, no-store"))
        start_response(f"{upstream.status} {upstream.reason}", upstream_headers)
    except Exception:
        response.close()
        raise
    return response

#!/usr/bin/env python3
"""HTTP listener restricted to trusted devices on the local network."""
import http.server
import os
import sqlite3

from security_https import Handler as HttpsHandler, ROOT
from security_access import authorized, peer_mac, same_origin
from security_audit import record
from systemd_listener import activated_server


class Handler(HttpsHandler):
    def access_environ(self):
        return {
            "WEBSITEPI_SEC_HTTP": "1",
            "REMOTE_ADDR": self.client_address[0],
            "HTTP_HOST": self.headers.get("Host", ""),
            "HTTP_ORIGIN": self.headers.get("Origin", ""),
            "HTTP_SEC_FETCH_SITE": self.headers.get("Sec-Fetch-Site", ""),
        }

    def request_origin_allowed(self):
        host = self.headers.get("Host", "").lower()
        if host not in ("skunkworkx.be", "skunkworkx.be:80", "10.0.0.11", "10.0.0.11:80"):
            return False
        return same_origin(self.access_environ())

    def require_access(self):
        try:
            environ = self.access_environ()
            mac = peer_mac(environ["REMOTE_ADDR"])
            allowed = authorized(environ, observed_mac=mac)
            record("allowed" if allowed else "denied", environ["REMOTE_ADDR"], mac,
                   browser=self.headers.get("User-Agent", ""))
            if allowed:
                return True
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            self.send_error(503, "SEC access check failed: " + str(error))
            return False
        self.send_error(403, "Trusted LAN device required")
        return False


def main():
    os.chdir(ROOT)
    media_directory = os.environ.get("WEBSITEPI_MEDIA_DIR", "")
    if not os.path.isabs(media_directory) or not os.path.isdir(media_directory):
        raise RuntimeError("WEBSITEPI_MEDIA_DIR must be an existing absolute directory")
    server = activated_server(Handler, 80, http.server.ThreadingHTTPServer)
    server.media_directory = media_directory
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

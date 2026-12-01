"""Read Wi-Fi association events from the local Realtek system log."""
import http.client
from html.parser import HTMLParser
import re


HOST = "192.168.100.254"
MAX_BYTES = 512 * 1024
MAX_EVENTS = 100
EVENT = re.compile(
    r"^(?P<time>[A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2})\s+"
    r"(?P<radio>wlan\d+):\s*(?P<message>.+)$"
)
MAC = re.compile(r"\b(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}\b")
WIFI_EVENT = re.compile(r"auth|associat|reject|denied|deny|disconnect", re.IGNORECASE)


class LogParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_log = False
        self.found = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag == "textarea" and dict(attrs).get("name") == "msg":
            if self.found:
                raise ValueError("Multiple router log fields found.")
            self.found = True
            self.in_log = True

    def handle_endtag(self, tag):
        if tag == "textarea" and self.in_log:
            self.in_log = False

    def handle_data(self, data):
        if self.in_log:
            self.parts.append(data)


def parse_log(page):
    parser = LogParser()
    parser.feed(page)
    parser.close()
    if not parser.found or parser.in_log:
        raise ValueError("Router log field is missing or incomplete.")
    events = []
    for line in "".join(parser.parts).splitlines():
        match = EVENT.match(line.strip())
        if not match:
            continue
        message = match.group("message")
        mac = MAC.search(message)
        if not mac or not WIFI_EVENT.search(message):
            continue
        events.append({
            "time": match.group("time"),
            "radio": match.group("radio"),
            "mac": mac.group().upper(),
            "message": message,
        })
    return list(reversed(events[-MAX_EVENTS:]))


def read_events():
    connection = http.client.HTTPConnection(HOST, timeout=5)
    try:
        connection.request("GET", "/syslog.asp", headers={"Connection": "close"})
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError("Router log returned HTTP %d." % response.status)
        data = response.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError("Router log response is too large.")
        return parse_log(data.decode("utf-8", "replace"))
    finally:
        connection.close()

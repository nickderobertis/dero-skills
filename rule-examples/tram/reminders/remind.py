"""Text every passenger whose pass runs out this week.

Reads the passes from PostgreSQL (DATABASE_URL) and sends through the hosted text
message service at TEXTS_URL.
"""

import json
import os
import sys
import urllib.error
import urllib.request

import psycopg

DUE = "SELECT phone FROM passes WHERE expires < now() + interval '7 days' ORDER BY phone"


def phones_due(connect=psycopg.connect) -> list[str]:
    with connect(os.environ["DATABASE_URL"]) as connection:
        return [phone for (phone,) in connection.execute(DUE)]


def send(phone: str) -> None:
    body = json.dumps({"to": phone, "text": "Your tram pass runs out this week."})
    request = urllib.request.Request(os.environ["TEXTS_URL"], body.encode())
    urllib.request.urlopen(request, timeout=10).close()


def main() -> int:
    for phone in phones_due():
        try:
            send(phone)
        except urllib.error.URLError as error:
            print(f"cannot text {phone}: {error}; run it again", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Check a running container from the outside; used by the CI."""

import socket
import sys
import time
import urllib.error
import urllib.request

HOST = "127.0.0.1"


def receive(port: int, size: int = 200) -> bytes:
    """Return the first bytes which a gateway sends."""
    with socket.create_connection((HOST, port), timeout=5) as connection:
        data = b""
        while len(data) < size and (part := connection.recv(4096)):
            data += part
        return data


def main() -> int:
    """Wait for the start and check every port."""
    for _ in range(30):
        try:
            data = {port: receive(port) for port in (1457, 60002, 8881)}
            if all(data.values()):
                break
        except OSError:
            pass
        time.sleep(1)
    else:
        print("The gateways send nothing")
        return 1
    if b" R " not in data[1457] or not data[60002].startswith(b"A"):
        print(f"Unexpected data: {data}")
        return 1
    try:
        urllib.request.urlopen(f"http://{HOST}:8099/", timeout=5)
    except urllib.error.HTTPError as err:
        # Only Home Assistant may open the web interface.
        if err.code == 403:
            print("The container works")
            return 0
    print("The web interface is open to everyone")
    return 1


if __name__ == "__main__":
    sys.exit(main())

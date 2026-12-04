#!/usr/bin/env python3
"""Tiny client for the AbletonMCP remote script (127.0.0.1:9877), used to build
"Les Rois du Monde (aplanos Rituel Edit)" in Live.

    python3 rois_live.py get_session_info
    python3 rois_live.py get_track_info '{"track_index": 0}'
    python3 rois_live.py --batch commands.json      # [{"type": ..., "params": {...}}, ...]
"""
import json
import socket
import sys

HOST, PORT = "127.0.0.1", 9877


def send(sock, cmd_type, params=None, timeout=90.0):
    sock.settimeout(timeout)
    sock.sendall(json.dumps({"type": cmd_type, "params": params or {}}).encode("utf-8"))
    buf = b""
    while True:
        chunk = sock.recv(65536)
        if not chunk:
            raise ConnectionError("connection closed by Live")
        buf += chunk
        try:
            return json.loads(buf.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            continue


def main():
    args = sys.argv[1:]
    with socket.create_connection((HOST, PORT), timeout=10) as s:
        if args and args[0] == "--batch":
            cmds = json.load(open(args[1], encoding="utf-8"))
            out = []
            for c in cmds:
                r = send(s, c["type"], c.get("params"))
                out.append({"cmd": c, "response": r})
                if r.get("status") != "success":
                    print(json.dumps(out, ensure_ascii=False, indent=1))
                    sys.exit(1)
            print(json.dumps(out, ensure_ascii=False, indent=1))
        else:
            params = json.loads(args[1]) if len(args) > 1 else {}
            print(json.dumps(send(s, args[0], params), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

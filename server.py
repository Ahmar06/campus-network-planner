#!/usr/bin/env python3
"""
Local server: simulator (index.html) ko localhost par chalata hai.
Browser mein jo bhi badlav karein, planner/departments.json khud update hoti hai
aur output/ ki configs khud dobara ban jati hain. Koi copy paste nahi.

Chalane ka tareeqa:  python server.py     (phir browser mein http://localhost:8000)
"""
import json, re, subprocess, sys, threading, webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CFG = ROOT / "planner" / "departments.json"
PLANNER = ROOT / "planner" / "campus_planner.py"
OUT = ROOT / "output"
NAME = re.compile(r"^[A-Za-z0-9_-]{1,20}$")
lock = threading.Lock()


def generate(cfg_path):
    r = subprocess.run([sys.executable, str(PLANNER), "plan", str(cfg_path), "-o", str(OUT)],
                       capture_output=True, text=True, cwd=str(ROOT))
    return r.returncode == 0, (r.stdout + r.stderr).strip()


def num(x, lo, hi):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and lo <= x <= hi


def validate(cfg):
    deps = cfg.get("departments") if isinstance(cfg, dict) else None
    if not isinstance(deps, list) or not deps:
        return "departments ki list chahiye"
    names, vlans = set(), set()
    for d in deps:
        if not isinstance(d, dict):
            return "har department object hona chahiye"
        n = d.get("name")
        if not isinstance(n, str) or not NAME.match(n) or n in names:
            return "department ka naam galat ya duplicate (sirf letters, numbers, - _)"
        names.add(n)
        v = d.get("vlan")
        if not isinstance(v, int) or isinstance(v, bool) or not 2 <= v <= 4094 or v in vlans:
            return f"{n}: vlan galat ya duplicate"
        vlans.add(v)
        for k, lo, hi in (("users", 1, 100000), ("mbps_per_user", .01, 10000),
                          ("concurrency", .01, 1), ("port_mbps", 1, 100000)):
            if not num(d.get(k), lo, hi):
                return f"{n}: {k} {lo} se {hi} ke beech hona chahiye"
        if not isinstance(d.get("switch"), str) or not NAME.match(d["switch"]):
            return f"{n}: switch ka naam galat"
    for d in deps:
        dt = d.get("deny_to", [])
        if not isinstance(dt, list) or any(t not in names for t in dt):
            return f"{d['name']}: deny_to mein galat naam"
    for k, lo, hi in (("growth", 0, 10), ("max_link_utilization", .1, 1),
                      ("max_oversubscription", 1, 1000), ("internet_share", .01, 1)):
        if not num(cfg.get(k), lo, hi):
            return f"{k} galat"
    return None


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(ROOT), **k)

    def log_message(self, fmt, *args):
        if "/api/" in (args[0] if args else ""):
            sys.stderr.write("[api] %s\n" % (args[0],))

    def reply(self, code, obj):
        body = json.dumps(obj, indent=2).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def local_only(self):
        host = self.headers.get("Host", "").rsplit(":", 1)[0]
        origin = self.headers.get("Origin")
        return host in ("localhost", "127.0.0.1") and (origin is None or origin.endswith("//" + self.headers.get("Host", "")))

    def do_GET(self):
        if self.path.split("?")[0] == "/api/config":
            if not self.local_only():
                return self.reply(403, {"ok": False, "error": "sirf localhost"})
            return self.reply(200, json.loads(CFG.read_text(encoding="utf-8")))
        return super().do_GET()

    def do_POST(self):
        if self.path != "/api/config":
            return self.reply(404, {"ok": False, "error": "not found"})
        if not self.local_only() or self.headers.get("Content-Type") != "application/json":
            return self.reply(403, {"ok": False, "error": "request qabool nahi"})
        n = int(self.headers.get("Content-Length") or 0)
        if not 0 < n <= 200000:
            return self.reply(400, {"ok": False, "error": "body ka size galat"})
        try:
            new = json.loads(self.rfile.read(n))
        except ValueError:
            return self.reply(400, {"ok": False, "error": "JSON galat hai"})
        err = validate(new)
        if err:
            return self.reply(400, {"ok": False, "error": err})
        with lock:
            cur = json.loads(CFG.read_text(encoding="utf-8"))
            for k in ("growth", "max_link_utilization", "max_oversubscription", "internet_share"):
                cur[k] = new[k]
            keep = ("name", "vlan", "users", "mbps_per_user", "concurrency", "port_mbps", "switch", "deny_to")
            cur["departments"] = [{k: d[k] for k in keep if k in d and not (k == "deny_to" and not d[k])}
                                  for d in new["departments"]]
            tmp = CFG.with_name("departments.tmp.json")
            tmp.write_text(json.dumps(cur, indent=2), encoding="utf-8")
            ok, log = generate(tmp)
            if ok:
                tmp.replace(CFG)
            else:
                tmp.unlink(missing_ok=True)
        return self.reply(200 if ok else 400, {"ok": ok, "error": None if ok else log})


def main():
    ok, log = generate(CFG)
    print("Configs:", "ready" if ok else "ERROR\n" + log)
    for port in range(8000, 8011):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    else:
        sys.exit("Port 8000-8010 khali nahi hain")
    url = f"http://localhost:{port}/"
    print(f"\nBrowser mein kholein: {url}\nBand karne ke liye Ctrl+C dabayen.\n")
    threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("Server band.")


if __name__ == "__main__":
    main()

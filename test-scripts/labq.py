"""Shared helpers for the incident-lab drill scripts.

Standard library only, so the scripts run anywhere `python3` and the `docker` CLI
are available. Used as a module by the sXX_*.py drills and as a small CLI:

    python3 test-scripts/labq.py state
    python3 test-scripts/labq.py prom 'sum(db_client_connection_count{job="openmu"})'
    python3 test-scripts/labq.py loki '{service_name="openmu"}' 5m
    python3 test-scripts/labq.py last '{service_name="openmu"}'
    python3 test-scripts/labq.py http http://localhost:8080/
    python3 test-scripts/labq.py events incident-lab-openmu
"""
from __future__ import annotations

import datetime
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

APP = "incident-lab-openmu"
DB = "incident-lab-db"
LGTM = "incident-lab-lgtm"
TOXI = "incident-lab-toxiproxy"
CONTAINERS = (APP, DB, LGTM, TOXI)

PANEL = "http://localhost:8080/"
GRAFANA = "http://localhost:3000"
TOXIPROXY = "http://localhost:8474"
PROM_URL = GRAFANA + "/api/datasources/proxy/uid/prometheus/api/v1/query"
LOKI_URL = GRAFANA + "/api/datasources/proxy/uid/loki"

GAME_PORTS = (44405, 44406, 45901, 45902, 45903, 45904, 45905, 45906, 45980)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Keep 3xx responses instead of following them."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)

# The drills treat a failed query or unparsable docker output as "no data" instead of
# aborting the whole run, so the query helpers catch exactly these.
_BAD_DATA = (OSError, ValueError, KeyError, IndexError, TypeError)


def run(*args, env=None):
    """Run a command in the lab directory; return stdout (or stderr) as text."""
    proc = subprocess.run(
        args,
        capture_output=True,
        text=True,
        cwd=str(REPO),
        env={**os.environ, **(env or {})},
        check=False,
    )
    return (proc.stdout or "").strip() or (proc.stderr or "").strip()


def compose(*args, env=None):
    """docker compose in the lab directory, with optional env overrides."""
    return run("docker", "compose", "--progress", "plain", *args, env=env)


def get_json(url, timeout=20):
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def prom(expr):
    """Instant PromQL query; first sample value as text, 'none' when empty."""
    try:
        result = get_json(PROM_URL + "?" + urllib.parse.urlencode({"query": expr}))["data"]["result"]
    except _BAD_DATA as exc:  # the drills must not die on a query typo
        return f"query-error: {exc}"
    return result[0]["value"][1] if result else "none"


def prom_num(expr, default=0.0):
    """Instant PromQL query as float; `default` when the result is empty or invalid."""
    try:
        return float(prom(expr))
    except ValueError:
        return default


def prom_series(expr):
    """Instant PromQL query; the raw result list (labels + value)."""
    try:
        return get_json(PROM_URL + "?" + urllib.parse.urlencode({"query": expr}))["data"]["result"]
    except _BAD_DATA:
        return []


def loki_count(selector, window="5m"):
    """Number of log lines matching the LogQL selector in the trailing window."""
    query = f"sum(count_over_time({selector} [{window}]))"
    try:
        result = get_json(LOKI_URL + "/loki/api/v1/query?" + urllib.parse.urlencode({"query": query}))
        data = result["data"]["result"]
    except _BAD_DATA:
        return 0.0
    return float(data[0]["value"][1]) if data else 0.0


def loki_last_age(selector, lookback=3600):
    """Age in seconds of the newest matching log line; None when there is none."""
    now = int(time.time())
    params = urllib.parse.urlencode(
        {
            "query": selector,
            "limit": "1",
            "direction": "backward",
            "start": str(now - lookback),
            "end": str(now),
        }
    )
    try:
        result = get_json(LOKI_URL + "/loki/api/v1/query_range?" + params)["data"]["result"]
    except _BAD_DATA:
        return None
    if not result or not result[0]["values"]:
        return None
    return int(now - int(result[0]["values"][0][0]) / 1e9)


def http(url, method="GET", timeout=20):
    """(status code, seconds). Code 0 means the connection failed.

    Redirects are not followed (like `curl` without `-L`), so the admin panel root
    reports its `302` instead of the `200` of the login page behind it.
    """
    started = time.time()
    req = urllib.request.Request(url, method=method)
    try:
        with _OPENER.open(req, timeout=timeout) as resp:
            resp.read()
            return resp.status, time.time() - started
    except urllib.error.HTTPError as err:
        err.read()
        return err.code, time.time() - started
    except (urllib.error.URLError, OSError):
        return 0, time.time() - started


def panel():
    """(status code, seconds) of the admin panel root page."""
    return http(PANEL)


def port_open(port, host="127.0.0.1", timeout=2):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def toxi(method, path, body=None):
    """Toxiproxy API call. Returns (response text, http status)."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(TOXIPROXY + path, data=data, method=method)
    if data:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.read().decode().strip() or "ok", resp.status
    except urllib.error.HTTPError as err:
        return err.read().decode().strip(), err.code
    except (urllib.error.URLError, OSError) as exc:
        return str(exc), 0


def _unix(stamp):
    """Docker's RFC3339 timestamp (nanosecond precision) as unix seconds."""
    text = stamp.rstrip("Z")
    if "." in text:
        head, frac = text.split(".", 1)
        text = head + "." + frac[:6]
    return datetime.datetime.fromisoformat(text).replace(tzinfo=datetime.UTC).timestamp()


def state(name=APP):
    """docker inspect summary of a lab container ({} when it does not exist)."""
    raw = run("docker", "inspect", name)
    if not raw:
        return {}
    try:
        info = json.loads(raw)[0]
    except _BAD_DATA:
        return {}
    st = info["State"]
    return {
        "status": st["Status"],
        "exit": st["ExitCode"],
        "oom": st["OOMKilled"],
        "restarts": info["RestartCount"],
        "started": st["StartedAt"][11:19],
        "uptime": int(time.time() - _unix(st["StartedAt"])),
        "memory": info["HostConfig"]["Memory"],
        "nanocpus": info["HostConfig"]["NanoCpus"],
        "health": st.get("Health", {}).get("Status", "-"),
    }


def app_logs(tail=200):
    proc = subprocess.run(
        ["docker", "logs", "--tail", str(tail), APP], capture_output=True, text=True, check=False
    )
    return (proc.stdout or "") + (proc.stderr or "")


def wait_app_ready(timeout=240):
    """Wait until OpenMU logged 'Finished starting'; return seconds or None."""
    started = time.time()
    while time.time() - started < timeout:
        if "Finished starting" in app_logs():
            return int(time.time() - started)
        time.sleep(3)
    return None


def wait_panel(timeout=90):
    """Wait until the admin panel answers (any HTTP status); seconds or None.

    The game logs 'Finished starting' a little before Kestrel accepts requests, so a
    drill that measures the panel right after startup waits for it explicitly.
    """
    started = time.time()
    while time.time() - started < timeout:
        code, _ = panel()
        if code:
            return int(time.time() - started)
        time.sleep(2)
    return None


def wait_db_healthy(timeout=120):
    """Wait for the database healthcheck; return seconds or None."""
    started = time.time()
    while time.time() - started < timeout:
        if state(DB).get("health") == "healthy":
            return int(time.time() - started)
        time.sleep(2)
    return None


def events(container=APP, since="1h", collect_seconds=2.0):
    """[(unix epoch, action)] from the docker event stream.

    `docker events` never ends on its own and `--until` did not terminate on Docker
    Desktop here, so the stream is read for a moment and then stopped.
    """
    proc = subprocess.Popen(
        [
            "docker", "events", "--since", since,
            "--filter", "container=" + container,
            "--format", "{{.Time}} {{.Action}}",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    try:
        out, _ = proc.communicate(timeout=collect_seconds)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, _ = proc.communicate()
    rows = []
    for line in (out or "").splitlines():
        parts = line.split(maxsplit=1)
        if len(parts) == 2 and parts[0].isdigit():
            rows.append((int(parts[0]), parts[1]))
    return rows


def alert_rule_count():
    """Number of Grafana-managed alert rules (-1 when the API is unreachable)."""
    try:
        data = get_json(GRAFANA + "/api/prometheus/grafana/api/v1/rules")
    except _BAD_DATA:
        return -1
    groups = data.get("data", {}).get("groups", [])
    return sum(len(group.get("rules", [])) for group in groups)


def logs_exported(grace=120, name=APP):
    """(ok, detail): does the newest log entry belong to the current container run?

    OpenMU logs its startup burst and then stays silent while idle, so a fixed
    freshness threshold ("newer than 180 s") would flag a healthy lab. What matters
    is that the startup burst of the running container reached Loki at all.
    """
    age = loki_last_age('{service_name="openmu"}')
    uptime = state(name).get("uptime", 0)
    return age is not None and age <= uptime + grace, f"newest entry {age}s old, container up {uptime}s"


def check(name, ok, detail="", warn=False):
    """Print one checklist row (PASS / WARN / FAIL) and return its status."""
    status = "PASS" if ok else ("WARN" if warn else "FAIL")
    print(f"  [{status:<4}] {name:<36} {detail}")
    return status


def _main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    cmd = argv[1]
    if cmd == "state":
        for name in CONTAINERS:
            info = state(name)
            if info:
                print(
                    name,
                    f"status={info['status']} started={info['started']} exit={info['exit']}"
                    f" oom={info['oom']} restarts={info['restarts']} health={info['health']}",
                )
    elif cmd == "prom":
        print(prom(argv[2]))
    elif cmd == "loki":
        print(loki_count(argv[2], argv[3] if len(argv) > 3 else "5m"))
    elif cmd == "last":
        print(loki_last_age(argv[2]))
    elif cmd == "http":
        code, seconds = http(argv[2])
        print(f"{code} {seconds:.3f}s")
    elif cmd == "events":
        for epoch, action in events(argv[2] if len(argv) > 2 else APP):
            print(epoch, action)
    else:
        print(f"unknown command {cmd!r}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv))

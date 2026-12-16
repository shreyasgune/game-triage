#!/usr/bin/env python3
"""Scenario 4: latency injection towards the admin panel (Toxiproxy).

Creates the `openmu-proxy` (8475 -> openmu-startup:8080), adds 2 s latency in both
directions, measures the user-visible delay against the direct port, and removes
the proxy again (also when the drill fails).
"""
import labq

PROXY = "/proxies/openmu-proxy"
DIRECT = labq.PANEL
VIA_PROXY = "http://localhost:8475/"
TOXIC_LATENCY_MS = 2000

print("== Scenario 4: latency injection (Toxiproxy -> admin panel) ==")
print("create proxy:", labq.toxi("POST", "/proxies", {
    "name": "openmu-proxy", "listen": "0.0.0.0:8475", "upstream": "openmu-startup:8080",
}))
try:
    print("downstream toxic:", labq.toxi("POST", PROXY + "/toxics", {
        "name": "latency", "type": "latency", "stream": "downstream", "toxicity": 1.0,
        "attributes": {"latency": TOXIC_LATENCY_MS},
    }))
    print("upstream toxic:  ", labq.toxi("POST", PROXY + "/toxics", {
        "name": "latency_upstream", "type": "latency", "stream": "upstream", "toxicity": 1.0,
        "attributes": {"latency": TOXIC_LATENCY_MS},
    }))
    print("toxics:", labq.toxi("GET", PROXY + "/toxics")[0][:300])

    for i in range(3):
        code_p, t_p = labq.http(VIA_PROXY)
        code_d, t_d = labq.http(DIRECT)
        print(f"  via proxy: {code_p} in {t_p:.3f}s | direct: {code_d} in {t_d:.3f}s")

    print("server-side spans stay fast — the delay is injected outside the process;")
    print("compare Tempo span durations / these metrics against the user's 4 s:")
    p95 = labq.prom('histogram_quantile(0.95, sum by (le) (rate(http_server_request_duration_seconds_bucket[2m])))')
    print(f"  http p95 (s): {p95}")
finally:
    print("\n-> cleanup: delete proxy (and its toxics)")
    print(" ", labq.toxi("DELETE", PROXY))
    print("proxies now:", labq.toxi("GET", "/proxies")[0][:200])

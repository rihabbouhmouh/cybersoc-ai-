#!/usr/bin/env python3
"""Controlled alert simulator (agreement section 1: "Wazuh *or* controlled alert simulator").

No student role in the team agreement owns deploying real Wazuh, and the agreement's own
architecture line treats a controlled simulator as an equally valid detection source -- not a
lesser fallback. This script posts synthetic AlertEvent payloads (contracts/models.py's
AlertEvent, agreement section 6.1) straight to this backend's alert-intake endpoint, exactly as a
real Wazuh webhook would. Everything downstream (incident creation, investigation, evidence,
response proposals) cannot tell the difference, since it only ever sees a validated AlertEvent --
and `source: "simulator"` is already a first-class value in AlertSource, not a workaround.

Usage (run against a locally running backend, e.g. `uvicorn backend.main:app --reload`):
    python scripts/alert_simulator.py --list
    python scripts/alert_simulator.py --scenario ssh_brute_force
    python scripts/alert_simulator.py --scenario ssh_brute_force --count 3 --interval 2
    python scripts/alert_simulator.py --all
    python scripts/alert_simulator.py --scenario port_scan --base-url http://localhost:8001

Adding a new scenario: add one entry to SCENARIOS below. Nothing else needs to change -- the CLI,
--list and --all all read from that dict.
"""
import argparse
import copy
import sys
import time
import uuid
from datetime import datetime, timezone

try:
    import requests
except ImportError:
    print("This script needs the 'requests' package (already in requirements.txt): "
          "pip install requests", file=sys.stderr)
    raise SystemExit(1)

DEFAULT_BASE_URL = "http://localhost:8000"

# Each value is an AlertPayload (contracts/models.py) minus `external_id`, which is filled in per
# send so repeated sends don't collide. `source_ip` is `None` for host-local detections (no
# single external IP to blame), matching AlertPayload's Optional[IPvAnyAddress].
SCENARIOS: dict[str, dict] = {
    "ssh_brute_force": {
        "title": "Repeated SSH failures",
        "severity": "high",
        "source_ip": "203.0.113.10",
        "target_host_id": "host-01",
        "rule_id": "ssh-bruteforce",
        "summary": "120 failed SSH authentication attempts in 5 minutes",
    },
    "port_scan": {
        "title": "TCP port scan detected",
        "severity": "medium",
        "source_ip": "198.51.100.23",
        "target_host_id": "host-02",
        "rule_id": "nmap-portscan",
        "summary": "Sequential connection attempts across 40 ports in under a minute",
    },
    "suspicious_login_geo": {
        "title": "Login from an unexpected country",
        "severity": "medium",
        "source_ip": "203.0.113.77",
        "target_host_id": "host-03",
        "rule_id": "impossible-travel",
        "summary": "Successful login 20 minutes and 9000km after the user's previous session",
    },
    "malware_signature_hit": {
        "title": "Known malware signature detected",
        "severity": "critical",
        "source_ip": None,
        "target_host_id": "host-04",
        "rule_id": "av-signature-match",
        "summary": "Endpoint AV flagged a file matching a known ransomware hash",
    },
    "privilege_escalation": {
        "title": "Unexpected privilege escalation",
        "severity": "high",
        "source_ip": None,
        "target_host_id": "host-05",
        "rule_id": "sudo-anomaly",
        "summary": "A non-admin account was added to the local administrators group",
    },
}


def build_alert(scenario: str, n: int) -> dict:
    if scenario not in SCENARIOS:
        raise SystemExit(f"Unknown scenario {scenario!r}. Use --list to see the available ones.")
    alert = copy.deepcopy(SCENARIOS[scenario])
    alert["external_id"] = f"sim-{scenario}-{n}-{uuid.uuid4().hex[:8]}"
    return {
        "schema_version": "1.0",
        "correlation_id": f"corr-sim-{uuid.uuid4().hex[:12]}",
        "event_id": f"evt-sim-{scenario}-{n}-{uuid.uuid4().hex[:8]}",
        "source": "simulator",
        "occurred_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "alert": alert,
    }


def send(base_url: str, scenario: str, n: int, *, sync_graph: bool = False) -> bool:
    if sync_graph and base_url.rstrip("/") not in (
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ):
        print("Graph sync requires the local integration backend", file=sys.stderr)
        return False

    payload = build_alert(scenario, n)
    url = f"{base_url.rstrip('/')}/api/v1/alerts"
    try:
        if sync_graph:
            response = requests.post(
                url, json=payload, timeout=10, allow_redirects=False
            )
        else:
            response = requests.post(url, json=payload, timeout=10)
    except requests.RequestException as exc:
        print(f"[{scenario} #{n}] could not reach {url}: {exc}", file=sys.stderr)
        return False
    if response.status_code == 202:
        body = response.json()
        print(f"[{scenario} #{n}] 202 accepted -> incident {body['incident_id']} (alert {body['alert_id']})")
        if sync_graph:
            try:
                from pathlib import Path

                root = str(Path(__file__).resolve().parents[1])
                if root not in sys.path:
                    sys.path.insert(0, root)

                from backend.graph_integration import sync_simulated_incident

                sync_simulated_incident(
                    body["incident_id"],
                    body["alert_id"],
                    payload["event_id"],
                )
                print(f"[{scenario} #{n}] GRAPH SYNC: OK")

            except Exception as exc:
                print(
                    f"[{scenario} #{n}] Alert accepted, graph sync failed: {type(exc).__name__}",
                    file=sys.stderr,
                )
                return False

        return True
    print(f"[{scenario} #{n}] {response.status_code} -> {response.text[:300]}", file=sys.stderr)
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL,
                         help=f"Backend base URL (default: {DEFAULT_BASE_URL})")
    parser.add_argument("--scenario", choices=sorted(SCENARIOS), help="One scenario to send")
    parser.add_argument("--all", action="store_true", help="Send every scenario once each pass")
    parser.add_argument("--count", type=int, default=1, help="How many passes to send (default: 1)")
    parser.add_argument("--interval", type=float, default=0.0, help="Seconds to wait between sends")
    parser.add_argument("--list", action="store_true", help="List available scenarios and exit")
    parser.add_argument(
        "--sync-graph",
        action="store_true",
        help="Synchronize simulated incidents to the local Neo4j demo graph",
    )
    args = parser.parse_args()

    if args.sync_graph and args.base_url.rstrip("/") not in (
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ):
        parser.error("--sync-graph requires the local integration backend")

    if args.list:
        for name, alert in sorted(SCENARIOS.items()):
            print(f"{name:24s} severity={alert['severity']:<13s} {alert['title']}")
        return 0

    if not args.scenario and not args.all:
        parser.error("pass --scenario NAME, --all, or --list")
    if args.count < 1:
        parser.error("--count must be at least 1")

    scenarios = sorted(SCENARIOS) if args.all else [args.scenario]
    ok = True
    for i in range(1, args.count + 1):
        for scenario in scenarios:
            ok = send(
                args.base_url,
                scenario,
                i,
                sync_graph=args.sync_graph,
            ) and ok
            if args.interval:
                time.sleep(args.interval)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

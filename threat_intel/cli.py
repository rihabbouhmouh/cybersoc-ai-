"""Local demo: python -m threat_intel.cli CVE-2021-44228 --mode offline."""
import argparse
import json
from uuid import uuid4

from threat_intel.contracts import EnrichmentRequest
from threat_intel.tools import threat_intelligence_tool


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cve_id")
    parser.add_argument("--mode", choices=["offline", "live"], default="offline")
    parser.add_argument("--incident-id", default="local-demo")
    args = parser.parse_args()
    request = EnrichmentRequest(correlation_id=str(uuid4()), request_id=str(uuid4()),
        incident_id=args.incident_id, cve_id=args.cve_id, mode=args.mode)
    response = json.loads(threat_intelligence_tool(request.model_dump_json()))
    print(json.dumps(response, indent=2))
    if "error" in response:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

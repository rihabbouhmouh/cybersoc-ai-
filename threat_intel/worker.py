"""Fixed read-only enrichment worker; no ingest or response action entry point."""
import contextlib
import os
import sqlite3
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

from threat_intel.contracts import EnrichmentRequest
from threat_intel.service import IntelService, IntelFailure
from threat_intel.tools import error_result


def execute(request):
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    try:
        return IntelService(live_enabled=os.getenv("TI_ENABLE_LIVE", "0") == "1").lookup(request)
    except IntelFailure as failure:
        return error_result(request, failure.code, failure.message, failure.retryable, failure.retry_after)
    except httpx.TimeoutException:
        return error_result(request, "TI_TIMEOUT", "CVE provider request timed out", True)
    except (httpx.TransportError, sqlite3.Error, OSError):
        return error_result(request, "TI_UNAVAILABLE", "Enrichment dependency unavailable", True)
    except (ValueError, KeyError, TypeError, StopIteration):
        return error_result(request, "TI_VALIDATION_FAILED", "CVE record failed validation")
    except Exception:
        return error_result(request, "TI_INTERNAL_ERROR", "Enrichment failed")


def main():
    request = EnrichmentRequest.model_validate_json(sys.stdin.read(5001))
    with contextlib.redirect_stdout(sys.stderr):
        result = execute(request)
    print(result.model_dump_json(exclude_none=True))


if __name__ == "__main__":
    main()

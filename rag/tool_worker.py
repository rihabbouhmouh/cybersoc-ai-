"""Internal subprocess worker. Receives one validated request on stdin."""
import contextlib
import sys

from pydantic import ValidationError

from rag.contracts import RetrievalRequest
from rag.tools import error_result


def execute(request):
    from neo4j.exceptions import AuthError, ServiceUnavailable, SessionExpired
    from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse
    from rag.service import retrieve
    try:
        return retrieve(request)
    except (TimeoutError, ServiceUnavailable, SessionExpired, ResponseHandlingException, ConnectionError):
        return error_result(request, "RETRIEVAL_UNAVAILABLE", "Retrieval dependency unavailable", True)
    except (AuthError, ImportError):
        return error_result(request, "RETRIEVAL_CONFIGURATION_ERROR", "Retrieval configuration requires attention")
    except UnexpectedResponse:
        # HTTP failures may include a missing index or bad configuration; do not
        # promise a retry will succeed without examining the service privately.
        return error_result(request, "RETRIEVAL_CONFIGURATION_ERROR", "Retrieval service rejected the operation")
    except (ValidationError, ValueError):
        return error_result(request, "RETRIEVAL_VALIDATION_FAILED", "Retrieval evidence failed validation")
    except RuntimeError:
        return error_result(request, "RETRIEVAL_CONFIGURATION_ERROR", "Retrieval backend is not ready")
    except Exception:
        return error_result(request, "RETRIEVAL_INTERNAL_ERROR", "Retrieval failed")


def main():
    request = RetrievalRequest.model_validate_json(sys.stdin.read(20_001))
    # Libraries may write startup/progress messages. stdout is reserved for JSON.
    with contextlib.redirect_stdout(sys.stderr):
        result = execute(request)
    print(result.model_dump_json(exclude_none=True))


if __name__ == "__main__":
    main()

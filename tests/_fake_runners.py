"""Runners used by tests/test_runner_loader.py (importable as the module `_fake_runners`)."""
from backend.runner import MockRunner


class GoodRunner(MockRunner):
    pass


def make_runner():
    return MockRunner()


INSTANCE = MockRunner()


class NeedsArguments:
    def __init__(self, required):
        pass

    def run(self, request, alerts, now, emit):
        raise NotImplementedError


class RaisesWhenCreated:
    def __init__(self):
        raise RuntimeError("password=hunter2")


class NoRunMethod:
    pass


class WrongSignature:
    def run(self, request):
        raise NotImplementedError


class AsyncRunner:
    async def run(self, request, alerts, now, emit):
        raise NotImplementedError


NOT_A_RUNNER = 42

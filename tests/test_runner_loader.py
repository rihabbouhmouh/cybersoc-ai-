"""RUNNER setting: pick the investigation runner by import path. Pure Python (no database)."""
import pytest

from backend.runner import MockRunner
from backend.runner_loader import RunnerConfigError, load_runner


@pytest.mark.parametrize("spec", [None, "", "  ", "mock"])
def test_default_is_the_mock_runner_with_the_configured_delay(spec):
    runner = load_runner(spec, mock_step_delay=0.25)
    assert isinstance(runner, MockRunner) and runner.step_delay == 0.25


def test_a_class_is_created_with_no_arguments():
    from _fake_runners import GoodRunner
    assert isinstance(load_runner("_fake_runners:GoodRunner"), GoodRunner)


def test_a_factory_function_is_called():
    assert isinstance(load_runner("_fake_runners:make_runner"), MockRunner)


def test_an_existing_instance_is_used_as_it_is():
    from _fake_runners import INSTANCE
    assert load_runner("_fake_runners:INSTANCE") is INSTANCE


@pytest.mark.parametrize("spec", [
    "no spaces allowed:x", "a.b", ":Name", "pkg.mod:", "pkg-mod:Name", "../evil:Name", "os:system;rm",
    "pkg.mod:Name()", "pkg.mod:Name x", "1pkg:Name"])
def test_malformed_specs_are_refused_before_anything_is_imported(spec):
    with pytest.raises(RunnerConfigError, match="not valid"):
        load_runner(spec)


def test_missing_module_names_the_module_and_the_fix():
    with pytest.raises(RunnerConfigError) as caught:
        load_runner("agents.nonexistent_runner:Thing")
    assert "agents.nonexistent_runner" in str(caught.value) and "virtual environment" in str(caught.value)


def test_missing_attribute_is_named():
    with pytest.raises(RunnerConfigError, match="has no 'Nope'"):
        load_runner("_fake_runners:Nope")


@pytest.mark.parametrize("spec,fragment", [
    ("_fake_runners:NeedsArguments", "no arguments"),
    ("_fake_runners:NoRunMethod", r"no run\(\) method"),
    ("_fake_runners:WrongSignature", "four arguments"),
    ("_fake_runners:AsyncRunner", "async"),
])
def test_runners_that_do_not_fit_are_refused_at_start_up(spec, fragment):
    with pytest.raises(RunnerConfigError, match=fragment):
        load_runner(spec)


def test_constructor_errors_are_summarised_without_their_text():
    with pytest.raises(RunnerConfigError) as caught:
        load_runner("_fake_runners:RaisesWhenCreated")
    assert "RuntimeError" in str(caught.value) and "hunter2" not in str(caught.value)


def test_something_that_is_not_a_runner_is_refused():
    with pytest.raises(RunnerConfigError, match="no run"):
        load_runner("_fake_runners:NOT_A_RUNNER")

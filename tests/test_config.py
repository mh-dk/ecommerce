import pytest

from ecommerce import config as config_module


def test_config_returns_a_set_variable(monkeypatch):
    monkeypatch.setenv("TEST_CONFIG_VAR", "value")

    assert config_module.config("TEST_CONFIG_VAR") == "value"


def test_config_falls_back_to_the_default(monkeypatch):
    monkeypatch.delenv("TEST_CONFIG_VAR", raising=False)

    assert config_module.config("TEST_CONFIG_VAR", "fallback") == "fallback"


def test_config_raises_when_missing_and_no_default(monkeypatch):
    monkeypatch.delenv("TEST_CONFIG_VAR", raising=False)

    with pytest.raises(ValueError, match="TEST_CONFIG_VAR"):
        config_module.config("TEST_CONFIG_VAR")


def test_config_falls_back_to_an_empty_default(monkeypatch):
    # an optional variable: the app and the tests come up without it
    monkeypatch.delenv("TEST_CONFIG_VAR", raising=False)

    assert config_module.config("TEST_CONFIG_VAR", "") == ""


def test_config_takes_a_variable_set_to_nothing_as_not_set(monkeypatch):
    monkeypatch.setenv("TEST_CONFIG_VAR", "")

    assert config_module.config("TEST_CONFIG_VAR", "fallback") == "fallback"
    with pytest.raises(ValueError, match="TEST_CONFIG_VAR"):
        config_module.config("TEST_CONFIG_VAR")


def test_config_gives_nothing_for_an_optional_variable_that_is_not_set(monkeypatch):
    # a password is one: without it, redis is reached without one
    monkeypatch.delenv("TEST_CONFIG_VAR", raising=False)

    assert config_module.config("TEST_CONFIG_VAR", optional=True) is None


def test_config_gives_an_optional_variable_that_is_set(monkeypatch):
    monkeypatch.setenv("TEST_CONFIG_VAR", "value")

    assert config_module.config("TEST_CONFIG_VAR", optional=True) == "value"

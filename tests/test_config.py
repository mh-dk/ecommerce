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

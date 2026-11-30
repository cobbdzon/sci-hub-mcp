import pytest

from sci_hub_mcp.config import Settings


def test_defaults():
    settings = Settings.from_env({})
    assert settings == Settings()
    assert settings.mirrors == (
        "https://sci-hub.ru",
        "https://sci-hub.red",
        "https://sci-hub.st",
        "https://sci-hub.su",
        "https://sci-hub.box",
    )
    assert settings.timeout == 30.0
    assert settings.max_retries == 2
    assert settings.verify_tls is False


def test_numeric_overrides():
    settings = Settings.from_env(
        {"SCI_HUB_TIMEOUT": "5", "SCI_HUB_MAX_RETRIES": "0"}
    )
    assert settings.timeout == 5.0
    assert settings.max_retries == 0


def test_mirror_parsing_adds_scheme_and_strips_slash():
    settings = Settings.from_env({"SCI_HUB_MIRRORS": " sci-hub.se/ , http://b.test "})
    assert settings.mirrors == ("https://sci-hub.se", "http://b.test")


def test_empty_mirrors_rejected():
    with pytest.raises(ValueError):
        Settings.from_env({"SCI_HUB_MIRRORS": " , "})


def test_bad_number_names_variable():
    with pytest.raises(ValueError, match="SCI_HUB_TIMEOUT"):
        Settings.from_env({"SCI_HUB_TIMEOUT": "abc"})


def test_bad_boolean_names_variable():
    with pytest.raises(ValueError, match="SCI_HUB_VERIFY_TLS"):
        Settings.from_env({"SCI_HUB_VERIFY_TLS": "maybe"})


def test_boolean_values():
    assert Settings.from_env({"SCI_HUB_VERIFY_TLS": "YES"}).verify_tls is True
    assert Settings.from_env({"SCI_HUB_VERIFY_TLS": "0"}).verify_tls is False

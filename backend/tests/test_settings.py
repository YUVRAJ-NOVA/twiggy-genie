"""On Vercel nobody types an address or says that it is the real website."""

import pytest

from twiggy.settings import Settings


def test_vercel_says_where_we_are(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TWIGGY_ENVIRONMENT", "development")  # From a copied .env file.
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setenv("VERCEL_PROJECT_PRODUCTION_URL", "twiggy-genie.vercel.app")
    settings = Settings(_env_file=None)
    assert settings.environment == "production"
    assert settings.web_url == "https://twiggy-genie.vercel.app"


def test_our_own_address_wins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TWIGGY_WEB_URL", "https://genie.example.com/")
    monkeypatch.setenv("VERCEL_PROJECT_PRODUCTION_URL", "twiggy-genie.vercel.app")
    assert Settings(_env_file=None).web_url == "https://genie.example.com"


def test_at_home_nothing_is_needed(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("VERCEL_ENV", "VERCEL_PROJECT_PRODUCTION_URL", "TWIGGY_WEB_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("TWIGGY_ENVIRONMENT", raising=False)
    settings = Settings(_env_file=None)
    assert (settings.environment, settings.web_url) == ("development", "http://localhost:3000")

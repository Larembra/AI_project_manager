import pytest
from fastapi import HTTPException
from cryptography.fernet import Fernet
from app.services.integrations import decrypt_token, encrypt_token, parse_github_repository, ensure_fine_grained_token


def test_github_token_encryption_round_trip(monkeypatch):
    from app.services import integrations
    monkeypatch.setattr(integrations.settings, "INTEGRATIONS_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    encrypted = encrypt_token("github_pat_sensitive_value")
    assert "github_pat_sensitive_value" not in encrypted
    assert decrypt_token(encrypted) == "github_pat_sensitive_value"


def test_github_token_encryption_requires_its_own_key(monkeypatch):
    from app.services import integrations
    monkeypatch.setattr(integrations.settings, "INTEGRATIONS_ENCRYPTION_KEY", "")
    with pytest.raises(HTTPException) as error:
        encrypt_token("github_pat_sensitive_value")
    assert error.value.status_code == 503


def test_parse_github_repository():
    assert parse_github_repository("https://github.com/owner/repository.git") == ("owner", "repository")
    assert parse_github_repository("owner/repository") == ("owner", "repository")


def test_ensure_fine_grained_token_accepts_trimmed_pat():
    assert ensure_fine_grained_token("  github_pat_example  ") == "github_pat_example"


@pytest.mark.parametrize("value", ["ghp_example", "gho_example", "", "  ", "random"])
def test_ensure_fine_grained_token_rejects_classic_and_invalid_tokens(value):
    with pytest.raises(HTTPException) as error:
        ensure_fine_grained_token(value)
    assert error.value.status_code == 422


@pytest.mark.parametrize("value", ["http://github.com/owner/repo", "https://example.com/owner/repo", "https://github.com/owner", "https://github.com/owner/repo/issues"])
def test_parse_github_repository_rejects_invalid_urls(value):
    with pytest.raises(HTTPException):
        parse_github_repository(value)

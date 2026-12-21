from backend.local import commands, settings


def test_worker_does_not_inherit_secrets(monkeypatch):
    monkeypatch.setenv("GITHUB_APP_PRIVATE_KEY", "private")
    monkeypatch.setenv("GH_TOKEN", "local")
    (_, api), (_, worker), (_, web) = commands(False)
    assert api["GITHUB_APP_PRIVATE_KEY"] == "private"
    assert not (worker.keys() & {"GITHUB_APP_PRIVATE_KEY", "GH_TOKEN", "GITHUB_SESSION_SECRET"})
    assert "GITHUB_APP_PRIVATE_KEY" not in web


def test_literal_env_only(tmp_path):
    config = tmp_path / "values"
    config.write_text('GITHUB_APP_PRIVATE_KEY="pem\\nkey"\nOTHER=skip\nGITHUB_APP_ID=$(ignored)\n')
    assert settings(config) == {"GITHUB_APP_PRIVATE_KEY":"pem\\nkey", "GITHUB_APP_ID":"$(ignored)"}


def test_multiline_pem_does_not_consume_following_settings(tmp_path):
    import pytest
    config = tmp_path / "values"
    pem = "-----BEGIN RSA PRIVATE KEY-----\nQUJDRA==\n-----END RSA PRIVATE KEY-----"
    for quote in ('"', "'", ""):
        config.write_text(f'GITHUB_APP_PRIVATE_KEY={quote}{pem}{quote}\nGITHUB_APP_ID=10\n')
        assert settings(config) == {"GITHUB_APP_PRIVATE_KEY": pem, "GITHUB_APP_ID": "10"}
    config.write_text('GITHUB_APP_PRIVATE_KEY="-----BEGIN PRIVATE KEY-----\nGITHUB_SESSION_SECRET=private')
    with pytest.raises(ValueError, match="Invalid multiline"):
        settings(config)

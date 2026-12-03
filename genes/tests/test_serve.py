"""Running without Docker: the generated secret key and `manage.py serve`."""
import pytest
from django.core.management import CommandError, call_command

from mgc_server.settings import stored_secret_key


def test_secret_key_is_generated_once_and_private(tmp_path):
    path = tmp_path / "data" / "secret_key"
    key = stored_secret_key(path)
    assert len(key) > 40 and stored_secret_key(path) == key
    assert path.stat().st_mode & 0o077 == 0


def test_serve_refuses_a_folder_without_a_release(tmp_path, settings):
    with pytest.raises(CommandError, match="No release"):
        call_command("serve", "--release", str(tmp_path))

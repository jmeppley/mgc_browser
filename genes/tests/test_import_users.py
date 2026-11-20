"""Tests for `manage.py import_users` (copying accounts from the old site)."""
import io
import json

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.management import CommandError, call_command

pytestmark = pytest.mark.django_db


def dump(tmp_path, users):
    """A file shaped like `manage.py dumpdata auth.user` output."""
    path = tmp_path / "users.json"
    path.write_text(json.dumps([{"model": "auth.user", "pk": n, "fields": u}
                                for n, u in enumerate(users, 1)]))
    return path


def old_user(username, password, **extra):
    fields = {"password": make_password(password), "last_login": "2025-03-01T10:00:00Z",
              "is_superuser": False, "username": username, "first_name": "A",
              "last_name": "B", "email": f"{username}@example.org", "is_staff": False,
              "is_active": True, "date_joined": "2024-01-02T03:04:05Z",
              "groups": [], "user_permissions": []}
    fields.update(extra)
    return fields


def run(path):
    out = io.StringIO()
    call_command("import_users", str(path), stdout=out)
    return out.getvalue()


def test_imports_users_with_working_passwords(tmp_path):
    path = dump(tmp_path, [
        old_user("alice", "alice-pass-123", is_superuser=True, is_staff=True),
        old_user("bob", "bob-pass-456", last_login=None,
                 groups=[1], user_permissions=[["view_clusterrep", "genes", "clusterrep"]]),
    ])
    out = run(path)
    assert "2 created, 0 updated" in out and "skipped groups, user_permissions" in out
    User = get_user_model()
    alice, bob = User.objects.get(username="alice"), User.objects.get(username="bob")
    assert alice.check_password("alice-pass-123") and bob.check_password("bob-pass-456")
    assert alice.is_superuser and alice.is_staff and not bob.is_staff
    assert alice.date_joined.isoformat() == "2024-01-02T03:04:05+00:00"
    assert alice.last_login.isoformat() == "2025-03-01T10:00:00+00:00"
    assert bob.last_login is None and bob.email == "bob@example.org"


def test_running_again_updates(tmp_path):
    run(dump(tmp_path, [old_user("carol", "first-pass-789")]))
    out = run(dump(tmp_path, [old_user("carol", "second-pass-789", email="new@example.org")]))
    assert "0 created, 1 updated" in out
    carol = get_user_model().objects.get(username="carol")
    assert carol.check_password("second-pass-789") and carol.email == "new@example.org"
    assert get_user_model().objects.filter(username="carol").count() == 1


def test_unreadable_file_is_an_error(tmp_path):
    with pytest.raises(CommandError):
        run(tmp_path / "missing.json")

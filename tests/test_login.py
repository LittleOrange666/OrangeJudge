"""Password storage: salted hashes, and upgrading accounts that still have the legacy unsalted SHA-256."""
import hashlib


def row(app, username):
    from modules import datas
    with app.app_context(), datas.SessionContext():
        data = datas.first(datas.User, username=username)
        return data.password_hash, data.password_sha256_hex


def make_account(app, username, password="secret1"):
    from modules import login
    with app.test_request_context():
        login.create_account(f"{username}@example.test", username, password)


def make_legacy_account(app, username, password="secret1"):
    from modules import datas
    with app.app_context(), datas.SessionContext():
        datas.add(datas.User(username=username, display_name=username, email=f"{username}@example.test",
                             password_sha256_hex=hashlib.sha256(password.encode()).hexdigest(), permissions=""))


def try_login(app, user_id, password):
    from modules import login
    with app.test_request_context():
        user, _ = login.try_login(user_id, password)
        return user is not None


def test_new_account_stores_salted_hash(app, unique):
    make_account(app, unique + "a")
    make_account(app, unique + "b")
    hash_a, legacy_a = row(app, unique + "a")
    hash_b, _ = row(app, unique + "b")
    assert legacy_a == ""
    assert hash_a and hash_a != hash_b  # same password, different salt
    assert hashlib.sha256(b"secret1").hexdigest() not in hash_a


def test_login_with_salted_hash(app, unique):
    make_account(app, unique)
    assert try_login(app, unique, "secret1")
    assert try_login(app, f"{unique}@example.test", "secret1")
    assert not try_login(app, unique, "wrong")


def test_legacy_account_is_upgraded_on_login(app, unique):
    make_legacy_account(app, unique)
    assert row(app, unique)[0] is None
    assert not try_login(app, unique, "wrong")
    assert row(app, unique)[0] is None  # a failed login changes nothing
    assert try_login(app, unique, "secret1")
    new_hash, legacy = row(app, unique)
    assert new_hash and legacy == ""
    assert try_login(app, unique, "secret1")
    assert not try_login(app, unique, "wrong")


def test_account_without_password_cannot_log_in(app, unique):
    from modules import login
    with app.test_request_context():
        login.create_account(f"{unique}@example.test", unique, None)
    assert not try_login(app, unique, "")


def test_change_password_api_accepts_legacy_and_salted(app, api, users, unique):
    make_legacy_account(app, unique)
    from modules import datas, login
    key = login.gen_key()
    with app.app_context(), datas.SessionContext():
        data = datas.first(datas.User, username=unique)
        data.api_key = login.try_hash(key)
        datas.add(data)
    headers = {"api-key": key}

    def change(old, new):
        return api.put("/accounts/settings/password", headers=dict(headers),
                       data={"old_password": old, "new_password": new}).status_code

    assert change("wrong", "secret2") == 403
    assert change("secret1", "secret2") == 200
    assert row(app, unique)[1] == ""
    assert change("secret2", "secret3") == 200
    assert try_login(app, unique, "secret3") and not try_login(app, unique, "secret2")

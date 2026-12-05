"""datas.SessionContext semantics and the migrations matching the models."""
import os
from pathlib import Path

import pytest
import sqlalchemy as sa


def new_user(username):
    from modules import datas
    return datas.User(username=username, display_name=username, email=f"{username}@example.test",
                      password_sha256_hex="x", permissions="")


def exists(username):
    from modules import datas
    with datas.SessionContext():
        return datas.first(datas.User, username=username) is not None


def test_commit_on_exit(app, unique):
    from modules import datas
    with app.app_context():
        with datas.SessionContext():
            datas.add(new_user(unique))
        assert exists(unique)


def test_rollback_on_exception(app, unique):
    from modules import datas
    with app.app_context():
        with pytest.raises(RuntimeError):
            with datas.SessionContext():
                datas.add(new_user(unique))
                datas.flush()
                raise RuntimeError("boom")
        assert not exists(unique)


def test_nested_contexts_share_one_session(app, unique):
    from modules import datas
    with app.app_context():
        with datas.SessionContext() as outer:
            with datas.SessionContext() as inner:
                assert inner is outer
                datas.add(new_user(unique))
            # the inner context does not commit on its own
            assert datas.get_session() is outer
        assert exists(unique)


def test_nested_exception_rolls_back_everything(app, unique):
    from modules import datas
    with app.app_context():
        with pytest.raises(ValueError):
            with datas.SessionContext():
                datas.add(new_user(unique + "a"))
                with datas.SessionContext():
                    datas.add(new_user(unique + "b"))
                    raise ValueError
        assert not exists(unique + "a") and not exists(unique + "b")


def test_no_session_outside_context_and_request(app):
    from modules import datas
    with app.app_context():
        with pytest.raises(RuntimeError, match="SessionContext"):
            datas.get_session()


def test_migrations_match_models(app, tmp_path):
    """Applying every migration to an empty database must give the schema of the current models."""
    from alembic.autogenerate import compare_metadata
    from alembic.operations import Operations
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory

    from modules import datas

    script = ScriptDirectory(str(Path(__file__).resolve().parent.parent / "migrations"))
    revisions = list(reversed(list(script.walk_revisions("base", "heads"))))
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'migrated.sqlite'}")
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            for rev in revisions:
                rev.module.upgrade()
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), datas.db.metadata)
        assert diff == []
        with Operations.context(MigrationContext.configure(conn)):
            for rev in reversed(revisions):
                rev.module.downgrade()
        assert sa.inspect(conn).get_table_names() == []


def test_migrations_form_a_single_chain():
    from alembic.script import ScriptDirectory
    script = ScriptDirectory(str(Path(__file__).resolve().parent.parent / "migrations"))
    assert len(script.get_heads()) == 1


# ---------- upgrade_schema() at startup ----------

def schema_diff(engine):
    from alembic.autogenerate import compare_metadata
    from alembic.runtime.migration import MigrationContext
    from modules import datas
    with engine.connect() as conn:
        return compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), datas.db.metadata)


def current_revision(engine):
    from alembic.runtime.migration import MigrationContext
    with engine.connect() as conn:
        return MigrationContext.configure(conn).get_current_revision()


def head_revision():
    from alembic.script import ScriptDirectory
    from modules import datas
    return ScriptDirectory(str(datas.MIGRATIONS_DIR)).get_current_head()


def apply_migrations_up_to(engine, target):
    """Build the schema of an older release the way create_all() did: no alembic_version table."""
    from alembic.operations import Operations
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory
    from modules import datas
    script = ScriptDirectory(str(datas.MIGRATIONS_DIR))
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            for rev in reversed(list(script.iterate_revisions(target, "base"))):
                rev.module.upgrade()


def test_upgrade_schema_on_empty_database(tmp_path):
    from modules import datas
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'empty.sqlite'}")
    datas.upgrade_schema(engine)
    assert current_revision(engine) == head_revision()
    assert schema_diff(engine) == []


@pytest.fixture(params=["sqlite", "mysql"])
def blank_engine(request, tmp_path):
    """An empty database; "mysql" runs only with ORANGEJUDGE_TEST_MYSQL_URL (a throwaway database, wiped)."""
    if request.param == "sqlite":
        yield sa.create_engine(f"sqlite:///{tmp_path / 'blank.sqlite'}")
        return
    url = os.environ.get("ORANGEJUDGE_TEST_MYSQL_URL")
    if not url:
        pytest.skip("ORANGEJUDGE_TEST_MYSQL_URL not set")
    engine = sa.create_engine(url)
    with engine.begin() as conn:
        conn.execute(sa.text("SET FOREIGN_KEY_CHECKS=0"))
        for table in sa.inspect(conn).get_table_names():
            conn.execute(sa.text(f"DROP TABLE `{table}`"))
    yield engine
    engine.dispose()


def test_upgrade_schema_on_legacy_create_all_database(blank_engine):
    from modules import datas
    engine = blank_engine
    apply_migrations_up_to(engine, datas.LEGACY_BASELINE_REVISION)
    with engine.begin() as conn:
        conn.execute(sa.text("INSERT INTO users (username, display_name, password_sha256_hex) "
                             "VALUES ('old', 'Old', 'abc')"))
        assert not sa.inspect(conn).has_table("alembic_version")
    datas.upgrade_schema(engine)
    assert current_revision(engine) == head_revision()
    assert schema_diff(engine) == []
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT username, password_sha256_hex, password_hash FROM users")).all() == \
               [("old", "abc", None)]


def test_upgrade_schema_stamps_database_already_at_newest_models(tmp_path):
    from modules import datas
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'fresh.sqlite'}")
    datas.db.metadata.create_all(engine)
    datas.upgrade_schema(engine)
    assert current_revision(engine) == head_revision()
    assert schema_diff(engine) == []


def test_upgrade_schema_is_idempotent(tmp_path):
    from modules import datas
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'twice.sqlite'}")
    datas.upgrade_schema(engine)
    datas.upgrade_schema(engine)
    assert current_revision(engine) == head_revision()


def test_upgrade_schema_on_create_all_database_with_password_hash(blank_engine):
    """A create_all() database of the release with salted passwords lacks problem_sets: it is upgraded from there."""
    from modules import datas
    engine = blank_engine
    apply_migrations_up_to(engine, datas.PASSWORD_HASH_REVISION)
    with engine.begin() as conn:
        assert not sa.inspect(conn).has_table("problem_sets")
    datas.upgrade_schema(engine)
    assert current_revision(engine) == head_revision()
    assert schema_diff(engine) == []

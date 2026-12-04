"""datas.SessionContext semantics and the migrations matching the models."""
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

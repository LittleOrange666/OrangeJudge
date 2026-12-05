"""
OrangeJudge, a competitive programming platform

Copyright (C) 2024-2026 LittleOrange666 (orangeminecraft123@gmail.com)

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU Affero General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU Affero General Public License for more details.

You should have received a copy of the GNU Affero General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""

import os
import traceback
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path
from typing import TypeVar, Type

from flask import has_request_context
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from flask_sqlalchemy.query import Query
from flask_sqlalchemy.session import Session
import sqlalchemy as sa
from sqlalchemy.exc import PendingRollbackError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.orm.attributes import flag_modified

from . import server, objs
from .constants import problem_path, contest_path, submission_path
from .objs import ContestData, ProblemInfo, SubmissionData, SubmissionResult

datafile = Path.cwd() / "data" / "data.sqlite"
sqlite_url = 'sqlite:///' + str(datafile)
app = server.app
if all(k in os.environ for k in ("MYSQL_DB", "MYSQL_USER", "MYSQL_PASSWORD", "MYSQL_HOST")):
    DB = os.environ["MYSQL_DB"]
    USER = os.environ["MYSQL_USER"]
    PASSWORD = os.environ["MYSQL_PASSWORD"]
    HOST = os.environ["MYSQL_HOST"]
    mysql_url = f"mysql+pymysql://{USER}:{PASSWORD}@{HOST}/{DB}"
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['SQLALCHEMY_DATABASE_URI'] = mysql_url
    app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
        "pool_pre_ping": True,
        "pool_recycle": 3600
    }
elif all(k in os.environ for k in ("POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_HOST")):
    DB = os.environ["POSTGRES_DB"]
    USER = os.environ["POSTGRES_USER"]
    PASSWORD = os.environ["POSTGRES_PASSWORD"]
    HOST = os.environ["POSTGRES_HOST"]
    postgres_url = f"postgresql+psycopg2://{USER}:{PASSWORD}@{HOST}/{DB}"
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['SQLALCHEMY_DATABASE_URI'] = postgres_url
    app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
        "pool_pre_ping": True,
        "pool_recycle": 3600
    }
else:
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = True
    app.config['SQLALCHEMY_DATABASE_URI'] = sqlite_url
db = SQLAlchemy(app)
migrate = Migrate(app, db)

_current_session: ContextVar = ContextVar("current_session", default=None)

class User(db.Model):
    """
    Represents a user in the database.

    Attributes:
        id (int): The primary key for the user.
        username (str): The unique username of the user.
        display_name (str): The display name of the user.
        email (str): The unique email address of the user.
        password_sha256_hex (str): Legacy unsalted SHA-256 of the password; emptied once password_hash is set.
        password_hash (str): Salted password hash (werkzeug format); None for accounts not upgraded yet.
        permissions (str): A semicolon-separated list of permissions for the user.
        owner_id (int): The ID of the owner, if applicable.
        submissions (relationship): The submissions made by the user.
        problems (relationship): The problems created by the user.
        contests (relationship): The contests created by the user.
        announcements (relationship): The announcements made by the user.
        api_key (str): The API key for the user, if applicable.
    """
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    username = db.Column(db.String(80), unique=True)
    display_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), unique=True)
    password_sha256_hex = db.Column(db.String(64), nullable=False)
    password_hash = db.Column(db.String(255), nullable=True)
    permissions = db.Column(db.String(100), default="")
    owner_id = db.Column(db.Integer, nullable=True)
    submissions = db.relationship('Submission', backref='user', lazy='dynamic')
    problems = db.relationship('Problem', backref='user', lazy='dynamic')
    contests = db.relationship('Contest', backref='user', lazy='dynamic')
    announcements = db.relationship('Announcement', backref='user', lazy='dynamic')
    api_key = db.Column(db.String(64), nullable=True)

    def __init__(self, **kwargs):
        """
        Initializes a new User instance.

        Args:
            **kwargs: Arbitrary keyword arguments.
        """
        super().__init__(**kwargs)

    def permission_list(self) -> list[str]:
        """
        Returns the list of permissions for the user.

        Returns:
            list[str]: A list of permissions.
        """
        return self.permissions.split(";")


class Submission(db.Model):
    """
    Represents a submission in the database.

    Attributes:
        id (int): The primary key for the submission.
        source (str): The source of the submission.
        time (datetime): The time of the submission.
        result (dict): The result of the submission.
        user_id (int): The ID of the user who made the submission.
        problem_id (int): The ID of the problem associated with the submission.
        contest_id (int): The ID of the contest associated with the submission.
        period_id (int): The ID of the period associated with the submission.
        language (str): The programming language of the submission.
        completed (bool): Whether the submission is completed.
        running (bool): Whether the submission is currently running.
        ce_msg (str): The compilation error message, if any.
        data (dict): Additional data associated with the submission.
        pid (str): The problem identifier of the submission.
        just_pretest (bool): Whether the submission is just a pretest.
        simple_result (str): A simplified result of the submission.
        queue_position (int): The position of the submission in the queue.
    """
    __tablename__ = 'submissions'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    source = db.Column(db.String(20), nullable=False)
    time = db.Column(db.DateTime, nullable=False)
    result = db.Column(db.JSON, nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    problem_id = db.Column(db.Integer, db.ForeignKey('problems.id'), nullable=False)
    contest_id = db.Column(db.Integer, db.ForeignKey('contests.id'), nullable=True)
    period_id = db.Column(db.Integer, db.ForeignKey('periods.id'), nullable=True)
    language = db.Column(db.String(20), nullable=False)
    completed = db.Column(db.Boolean, default=False)
    running = db.Column(db.Boolean, default=False)
    ce_msg = db.Column(db.Text, nullable=True)
    data = db.Column(db.JSON)
    pid = db.Column(db.String(20), nullable=False)
    just_pretest = db.Column(db.Boolean, default=False)
    simple_result = db.Column(db.String(300), nullable=True)
    simple_result_flag = db.Column(db.String(20), nullable=False)
    queue_position = db.Column(db.Integer, nullable=False)

    def __init__(self, **kwargs):
        """
        Initializes a new Submission instance.

        Args:
            **kwargs: Arbitrary keyword arguments.
        """
        super().__init__(**kwargs)

    @property
    def path(self) -> Path:
        """
        Returns the path to the submission.

        Returns:
            Path: The path to the submission.
        """
        return submission_path / str(self.id)

    @property
    def datas(self) -> SubmissionData:
        """
        Returns the data associated with the submission.

        Returns:
            SubmissionData: The data associated with the submission.
        """
        dat = self.data or {}
        return SubmissionData(**dat)

    @datas.setter
    def datas(self, value: SubmissionData):
        """
        Sets the data associated with the submission.

        Args:
            value (SubmissionData): The data to set.
        """
        self.data = objs.as_dict(value)
        flag_modified(self, "data")

    @property
    def results(self) -> SubmissionResult:
        """
        Returns the results of the submission.

        Returns:
            SubmissionResult: The results of the submission.
        """
        res = self.result or {}
        return SubmissionResult(**res)

    @results.setter
    def results(self, value: SubmissionResult):
        """
        Sets the results of the submission.

        Args:
            value (SubmissionResult): The results to set.
        """
        self.result = objs.as_dict(value)
        flag_modified(self, "result")


class Problem(db.Model):
    """
    Represents a problem in the database.

    Attributes:
        id (int): The primary key for the problem.
        pid (str): The unique problem identifier.
        name (str): The name of the problem.
        data (dict): The data associated with the problem.
        new_data (dict): The modifying version of the data associated with the problem.
        is_public (bool): Whether the problem is public.
        submissions (relationship): The submissions related to the problem.
        user_id (int): The ID of the user who created the problem.
        editing (bool): Whether the problem is currently being edited.
        edit_time (datetime): The time when the problem was last edited.
    """
    __tablename__ = 'problems'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    pid = db.Column(db.String(20), unique=True)
    name = db.Column(db.String(120), nullable=False)
    data = db.Column(db.JSON, nullable=False)
    new_data = db.Column(db.JSON, nullable=False)
    is_public = db.Column(db.Boolean, default=False)
    submissions = db.relationship('Submission', backref='problem', lazy='dynamic')
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    editing = db.Column(db.Boolean, default=False)
    edit_time = db.Column(db.DateTime)

    def __init__(self, **kwargs):
        """
        Initializes a new Problem instance.

        Args:
            **kwargs: Arbitrary keyword arguments.
        """
        super().__init__(**kwargs)

    def lang_allowed(self, lang: str) -> bool:
        """
        Check if the given language is allowed for the problem.

        Args:
            lang (str): The programming language to check.

        Returns:
            bool: True if the language is allowed, False otherwise.
        """
        return (self.datas.languages.get(lang, True) and
                (not self.datas.runner_enabled or lang in self.datas.runner_source.keys()))

    @property
    def path(self) -> Path:
        """
        Get the path to the problem.

        Returns:
            Path: The path to the problem.
        """
        return problem_path / self.pid

    @property
    def datas(self) -> ProblemInfo:
        """
        Get the data associated with the problem.

        Returns:
            ProblemInfo: The data associated with the problem.
        """
        return ProblemInfo(**self.data)

    @datas.setter
    def datas(self, value: ProblemInfo):
        """
        Set the data associated with the problem.

        Args:
            value (ProblemInfo): The data to set.
        """
        self.data = objs.as_dict(value)
        flag_modified(self, "data")

    @property
    def new_datas(self) -> ProblemInfo:
        """
        Get the modifying version of the data associated with the problem.

        Returns:
            ProblemInfo: The modifying version of the data associated with the problem.
        """
        return ProblemInfo(**self.new_data)

    @new_datas.setter
    def new_datas(self, value: ProblemInfo):
        """
        Set the modifying version of the data associated with the problem.

        Args:
            value (ProblemInfo): The new data to set.
        """
        self.new_data = objs.as_dict(value)
        flag_modified(self, "new_data")


class Contest(db.Model):
    """
    Represents a contest in the database.

    Attributes:
        id (int): The primary key for the contest.
        cid (str): The unique contest identifier.
        name (str): The name of the contest.
        submissions (relationship): The submissions related to the contest.
        periods (relationship): The periods related to the contest.
        user_id (int): The ID of the user who created the contest.
        data (dict): The data associated with the contest.
        main_period_id (int): The ID of the main period, if applicable.
        announcements (relationship): The announcements related to the contest.
    """
    __tablename__ = 'contests'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    cid = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    submissions = db.relationship('Submission', backref='contest', lazy='dynamic')
    periods = db.relationship('Period', backref='contest', lazy='dynamic')
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    data = db.Column(db.JSON, nullable=False)
    main_period_id = db.Column(db.Integer, nullable=True)
    announcements = db.relationship('Announcement', backref='contest', lazy='dynamic')
    hidden = db.Column(db.Boolean, default=False, nullable=False)

    def can_virtual(self) -> bool:
        """
        Check if the contest can be virtual.

        This method checks if the contest can be virtual based on the main period and practice settings.

        Returns:
            bool: True if the contest can be virtual, False otherwise.
        """
        if not self.main_period_id:
            return False
        per: Period = get_by_id(Period, self.main_period_id)
        return (self.datas.practice == objs.PracticeType.public) and per is not None and per and per.is_over()

    @property
    def path(self) -> Path:
        """
        Get the path to the contest.

        Returns:
            Path: The path to the contest.
        """
        return contest_path / self.cid

    @property
    def datas(self) -> ContestData:
        """
        Get the data associated with the contest.

        Returns:
            ContestData: The data associated with the contest.
        """
        return ContestData(**self.data)

    @datas.setter
    def datas(self, value: ContestData):
        """
        Set the data associated with the contest.

        Args:
            value (ContestData): The data to set.
        """
        self.data = objs.as_dict(value)
        flag_modified(self, "data")


class Period(db.Model):
    """
    Represents a period in the database.

    Attributes:
        id (int): The primary key for the period.
        start_time (datetime): The start time of the period.
        end_time (datetime): The end time of the period.
        running (bool): Whether the period is currently running.
        ended (bool): Whether the period has ended.
        is_virtual (bool): Whether the period is virtual.
        judging (bool): Whether the period is in the judging phase.
        contest_id (int): The ID of the contest associated with the period.
        submissions (relationship): The submissions related to the period.
    """
    __tablename__ = 'periods'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    start_time = db.Column(db.DateTime, nullable=False)
    end_time = db.Column(db.DateTime, nullable=False)
    running = db.Column(db.Boolean, default=False)
    ended = db.Column(db.Boolean, default=False)
    is_virtual = db.Column(db.Boolean, default=False)
    judging = db.Column(db.Boolean, default=False)
    contest_id = db.Column(db.Integer, db.ForeignKey('contests.id'), nullable=False)
    submissions = db.relationship('Submission', backref='period', lazy='dynamic')

    def is_running(self):
        """
        Check if the period is currently running.

        Returns:
            bool: True if the current time is within the start and end time, False otherwise.
        """
        now = datetime.now()
        return self.start_time <= now <= self.end_time

    def is_over(self):
        """
        Check if the period is over.

        Returns:
            bool: True if the current time is after the end time, False otherwise.
        """
        now = datetime.now()
        return now > self.end_time

    def is_started(self):
        """
        Check if the period has started.

        Returns:
            bool: True if the current time is after the start time, False otherwise.
        """
        now = datetime.now()
        return now >= self.start_time


class Announcement(db.Model):
    """
    Represents an announcement in the database.

    Attributes:
        id (int): The primary key for the announcement.
        time (datetime): The time the announcement was made.
        title (str): The title of the announcement.
        content (str): The content of the announcement.
        reply (str): The reply to the announcement, if any.
        reply_name (str): The name of the person who replied, if any.
        contest_id (int): The ID of the contest associated with the announcement.
        user_id (int): The ID of the user who made the announcement.
        public (bool): Whether the announcement is public.
        question (bool): Whether the announcement is a question.
    """
    __tablename__ = 'announcements'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    time = db.Column(db.DateTime, nullable=False)
    title = db.Column(db.String(80), nullable=False)
    content = db.Column(db.String(1000), nullable=False)
    reply = db.Column(db.String(1000), nullable=True)
    reply_name = db.Column(db.String(80), nullable=True)
    contest_id = db.Column(db.Integer, db.ForeignKey('contests.id'), nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    public = db.Column(db.Boolean, default=True, nullable=False)
    question = db.Column(db.Boolean, default=False, nullable=False)


class ProblemSet(db.Model):
    """
    A list of public problems an administrator groups together (e.g. by topic).

    Attributes:
        id (int): The primary key for the problem set.
        name (str): The name of the problem set.
        description (str): The description of the problem set.
        problems (list[str]): The pids of the problems, in display order. Problems that are deleted or no longer
            public stay in the list but are not shown.
    """
    __tablename__ = 'problem_sets'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=False)
    problems = db.Column(db.JSON, nullable=False)


MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"
# Databases made by create_all() before migrations ran at startup have no alembic_version table;
# they are taken to be at this revision, the last one before migrations were applied automatically.
LEGACY_BASELINE_REVISION = "168211d17a55"
# create_all() databases are recognised by the newest table or column they already have
PASSWORD_HASH_REVISION = "5f2a9c3e7b14"


def upgrade_schema(engine: sa.engine.Engine | None = None) -> None:
    """
    Bring the database schema up to the latest migration; run once at startup, before init().

    An empty database gets every migration. A database without an alembic_version table (made by create_all())
    is first stamped at LEGACY_BASELINE_REVISION, or at the head when it already has the newest columns.
    """
    from alembic.operations import Operations
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory

    script = ScriptDirectory(str(MIGRATIONS_DIR))
    head = script.get_current_head()
    with (engine or db.engine).begin() as conn:
        ctx = MigrationContext.configure(conn)
        current = ctx.get_current_revision()
        inspector = sa.inspect(conn)
        if current is None and inspector.has_table("users"):
            columns = {col["name"] for col in inspector.get_columns("users")}
            if inspector.has_table("problem_sets"):
                current = head
            elif "password_hash" in columns:
                current = PASSWORD_HASH_REVISION
            else:
                current = LEGACY_BASELINE_REVISION
            ctx.stamp(script, current)
        if current == head:
            return
        pending = reversed(list(script.iterate_revisions(head, current or "base")))
        with Operations.context(ctx):
            for rev in pending:
                rev.module.upgrade()
                ctx.stamp(script, rev.revision)


def init():
    db.create_all()


T = TypeVar('T')


@contextmanager
def SessionContext():
    """
    Provide a transactional scope around a series of operations.

    This context manager yields a SQLAlchemy session. If the context is within a Flask request,
    it uses the Flask session. Otherwise, it creates a new session and manages its lifecycle.

    Yields:
        SQLAlchemy session: The database session to be used within the context.

    Raises:
        Exception: If an error occurs during the session, it rolls back the transaction.
    """
    if _current_session.get() is not None:
        yield _current_session.get()
    else:
        session = sessionmaker(bind=db.engine)()
        token = _current_session.set(session)
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()
            _current_session.reset(token)
        # logger.info("Session closed")


def get_session() -> Session:
    """
    Retrieve the current SQLAlchemy session.

    This function retrieves the current session from the context variable. If no session is found,
    it checks if the function is being called within a Flask request context. If so, it uses the Flask session.
    Otherwise, it raises a RuntimeError.

    Returns:
        Session: The current SQLAlchemy session.

    Raises:
        RuntimeError: If no session is found in a non-request context.
    """
    session = _current_session.get()
    if session is None:
        if has_request_context():
            session = db.session
        else:
            raise RuntimeError("No session found in non-request context. Use SessionContext.")
    return session


def add(*add_objs):
    """
    Add the given objects to the database session.

    This function retrieves the current SQLAlchemy session and adds the provided objects to it.

    Args:
        *add_objs: Variable length argument list of objects to add to the database session.
    """
    session = _current_session.get()
    if session is None:
        raise RuntimeError("SessionContext is required to add objects.")
    for obj in add_objs:
        session.add(obj)


def delete(*del_objs):
    """
    Delete the given objects from the database session.

    This function retrieves the current SQLAlchemy session and deletes the provided objects from it.

    Args:
        *del_objs: Variable length argument list of objects to delete from the database session.
    """
    session = _current_session.get()
    if session is None:
        raise RuntimeError("SessionContext is required to delete objects.")
    for obj in del_objs:
        session.delete(obj)


def flush():
    """
    Flush the current SQLAlchemy session.

    This function retrieves the current SQLAlchemy session and flushes it, sending all pending changes to the database.
    """
    session = get_session()
    session.flush()


def query(model_class: Type[T]) -> Query[T]:
    """
    Query the database for the given model class.

    This function retrieves the current SQLAlchemy session and returns a query object for the specified model class.

    Args:
        model_class (Type[T]): The model class to query.

    Returns:
        Query[T]: A query object for the specified model class.
    """
    session = get_session()
    return session.query(model_class)


def get_by_id(model_class: Type[T], _id: int) -> T | None:
    """
    Retrieve an object by its ID.

    This function retrieves the current SQLAlchemy session and returns the object of the specified model class with the given ID.

    Args:
        model_class (Type[T]): The model class of the object to retrieve.
        _id (int): The ID of the object to retrieve.

    Returns:
        T | None: The object of the specified model class with the given ID, or None if not found.
    """
    session = get_session()
    return session.get(model_class, _id)


def get_or_404(model_class: Type[T], _id: int, msg: str | None = None) -> T:
    """
    Retrieve an object by its ID or raise a 404 error.

    This function retrieves an object of the specified model class by its ID. If the object
    is not found, it raises a 404 error with an optional custom message. This function can
    only be used within a Flask request context.

    Args:
        model_class (Type[T]): The model class of the object to retrieve.
        _id (int): The ID of the object to retrieve.
        msg (str | None, optional): A custom error message to display if the object is not found. Defaults to None.

    Returns:
        T: The object of the specified model class with the given ID.

    Raises:
        RuntimeError: If called outside of a Flask request context.
        error 404: If the object is not found.
    """
    if not has_request_context():
        raise RuntimeError("get_or_404 can only be used in a request context.")
    if msg is None:
        return db.get_or_404(model_class, _id)
    else:
        res = db.get(model_class, _id)
        if res is None:
            server.custom_abort(404, msg)
        return res


def do_filter(model_class: Type[T], *args) -> Query[T]:
    """
    Filter the database query by the given criteria.

    This function retrieves the current SQLAlchemy session and returns a query object for the specified model class,
    filtered by the provided criteria.

    Args:
        model_class (Type[T]): The model class to query.
        *args: Positional arguments for filtering the query.

    Returns:
        Query[T]: A query object for the specified model class, filtered by the provided criteria.
    """
    session = get_session()
    return session.query(model_class).filter(*args)


def filter_by(model_class: Type[T], **kwargs) -> Query[T]:
    """
    Filter the database query by the given criteria.

    This function retrieves the current SQLAlchemy session and returns a query object for the specified model class,
    filtered by the provided criteria.

    Args:
        model_class (Type[T]): The model class to query.
        **kwargs: Keyword arguments for filtering the query.

    Returns:
        Query[T]: A query object for the specified model class, filtered by the provided criteria.
    """
    session = get_session()
    return session.query(model_class).filter_by(**kwargs)


def get_all(model_class: Type[T], **kwargs) -> list[T]:
    session = get_session()
    if kwargs:
        if session.query(model_class).filter_by(**kwargs).count() > 0:
            return session.query(model_class).filter_by(**kwargs).all()
    else:
        if session.query(model_class).count() > 0:
            return session.query(model_class).all()
    return []


def count(model_class: Type[T], **kwargs) -> int:
    """
    Count the number of records in the database for the given model class.

    This function retrieves the current SQLAlchemy session and returns the count of records
    for the specified model class, filtered by the provided criteria.

    Args:
        model_class (Type[T]): The model class to query.
        **kwargs: Keyword arguments for filtering the query.

    Returns:
        int: The count of records that match the given criteria.
    """
    session = get_session()
    if kwargs:
        return session.query(model_class).filter_by(**kwargs).count()
    else:
        return session.query(model_class).count()


def first(model_class: Type[T], **kwargs) -> T | None:
    """
    Retrieve the first record that matches the given criteria.

    This function retrieves the current SQLAlchemy session and returns the first record
    of the specified model class that matches the provided criteria.

    Args:
        model_class (Type[T]): The model class to query.
        **kwargs: Keyword arguments for filtering the query.

    Returns:
        T | None: The first record that matches the given criteria, or None if no match is found.
    """
    session = get_session()
    if kwargs:
        if session.query(model_class).filter_by(**kwargs).count() > 0:
            return session.query(model_class).filter_by(**kwargs).first()
    else:
        if session.query(model_class).count() > 0:
            return session.query(model_class).first()
    return None


def first_or_404(model_class: Type[T], msg: str | None = None, **kwargs) -> T:
    """
    Retrieve the first record that matches the given criteria or raise a 404 error.

    This function retrieves the current SQLAlchemy session and returns the first record
    of the specified model class that matches the provided criteria. If no match is found,
    it raises a 404 error.

    Args:
        model_class (Type[T]): The model class to query.
        msg (str | None, optional): A custom error message to display if no record is found. Defaults to None.
        **kwargs: Keyword arguments for filtering the query.

    Returns:
        T: The first record that matches the given criteria.

    Raises:
        RuntimeError: If not in a request context.
    """
    if not has_request_context():
        raise RuntimeError("first_or_404 can only be used in a request context.")
    if msg is None:
        return db.session.query(model_class).filter_by(**kwargs).first_or_404()
    else:
        res = first(model_class, **kwargs)
        if res is None:
            server.custom_abort(404, msg)
        return res

import io
import logging
import json
import datetime
from typing import Optional


import orchestrator

import sqlalchemy as sa
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.ext.associationproxy import association_proxy, AssociationProxy
from sqlalchemy.ext.orderinglist import ordering_list
from sqlalchemy.ext.asyncio import AsyncAttrs
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy import select
from sqlalchemy import create_engine, create_mock_engine
from sqlalchemy.ext.mutable import MutableList
from sqlalchemy.types import TypeDecorator, VARCHAR

QCONV = {}

#______________________________________________________________________________
# The persistent schema
#______________________________________________________________________________
class Base(AsyncAttrs,DeclarativeBase):
    pass

# [---CUSTO---]
# Data model classes and global variables

from enum import IntEnum
from typing import Any
from textwrap import indent
import pickle

import aiohttp

class ExecStatus(IntEnum):
    READY = 0
    EXECUTING = 1
    ERROR = 2       # Cannot execute, stop the execution
    DONE = 3        # Done, output is available
    EXCEPTION = 4   # Exception was raised. Workflow is stopped until error is fixed and retry is called
    SUSPENDED = 5   # waiting for long processing result, e.g. human action - resume is expected
    LOCKED = 6      # when suspended, a task can be locked by an owner
    ABORTED = 7     # AbortException was raised

# Custom type to store INTEGER on the database (and save space)
class IntEnumType(sa.TypeDecorator):
    impl = sa.Integer
    cache_ok = True

    def __init__(self, enum_class, *args, **kwargs):
        self.enum_class = enum_class
        super().__init__(*args, **kwargs)

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return int(value)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return self.enum_class(value)

class Task(Base):
    __tablename__ = 'TASK'
    id: Mapped[str] = mapped_column(sa.String(100), primary_key=True, index=True)
    # Foreign key to build the "tasks" list, representing the history of the execution of the tasks
    workflow_id: Mapped[Optional[str]] = mapped_column(sa.ForeignKey("WORKFLOW.id"), index=True)
    # Foreign key to build the "me" task, representing the exec info of the whole workflow
    myself_id: Mapped[Optional[str]] = mapped_column(sa.ForeignKey("WORKFLOW.id"), index=True)

    # Attributes of the task
    name: Mapped[str] = mapped_column(sa.String(100))
    status: Mapped[ExecStatus] = mapped_column(IntEnumType(ExecStatus), nullable=False, default=ExecStatus.READY, index=True)
    priority: Mapped[int] = mapped_column(default=0)
    input_args: Mapped[Optional[list[Any]]] = mapped_column(sa.JSON())
    input_kw: Mapped[Optional[dict[str, Any]]] = mapped_column(sa.JSON())
    output: Mapped[Optional[Any]] = mapped_column(sa.JSON())
    # we need an exception object which can be pickled so that the replay will behave correctly
    exception: Mapped[Optional[Exception]] = mapped_column(sa.PickleType)
    owner: Mapped[Optional[str]] = mapped_column(sa.String(100))    # valid only if task is LOCKED
    created_ts: Mapped[Optional[str]] = mapped_column(sa.DateTime(timezone=True), default=lambda: datetime.datetime.now().astimezone())
    updated_ts: Mapped[Optional[str]] = mapped_column(sa.DateTime(timezone=True), default=lambda: datetime.datetime.now().astimezone())

    def __str__(self):
        if self.output or self.status==ExecStatus.DONE:
            return f"{self.name:20}: {self.status.name:10}  @ {self.updated_ts.isoformat('T','milliseconds')} => {self.output!r}"
        if self.exception:
            return f"{self.name:20}: {self.status.name:10}  @ {self.updated_ts.isoformat('T','milliseconds')} => EXCEPTION: {self.exception}"
        return f"{self.name:20}: {self.status.name:10}  @ {self.updated_ts.isoformat('T','milliseconds')}"

    def to_dict(t):
        return dict(
                id=t.id,
                name=t.name,
                status=t.status.name,
                priority=t.priority,
                input_args=t.input_args,
                input_kw=t.input_kw,
                output=t.output,
                exception=str(t.exception) if t.exception is not None else None,
                owner=str(t.owner) if t.owner else None,
                created_ts=t.created_ts.isoformat('T','milliseconds'),
                updated_ts=t.updated_ts.isoformat('T','milliseconds'),
            )

class Workflow(Base):
    __tablename__ = 'WORKFLOW'
    id: Mapped[str] = mapped_column(sa.String(100), primary_key=True, index=True)
    status: Mapped[Optional[str]] = mapped_column(sa.String(100), default="", index=True)
    # Values range from 0 to 9. 0 indicates the lowest priority, 9 indicates the highest priority.
    priority: Mapped[int] = mapped_column(default=0)
    context: Mapped[Optional[Any]] = mapped_column(sa.JSON())
    tasks: Mapped[list[Task]] = relationship(cascade="all, delete-orphan", foreign_keys=[Task.workflow_id], order_by=Task.created_ts, lazy='immediate')
    me: Mapped[Task] = relationship(cascade="all, delete-orphan", foreign_keys=[Task.myself_id], lazy='immediate')

    @staticmethod
    def find_by_id(session, id):
        res = session.scalars(select(Workflow).where(Workflow.id==id))
        l = list(res)
        if l:
            return l[0]
        return None

    @staticmethod
    async def afind_by_id(session, id):
        res = await session.execute(select(Workflow).where(Workflow.id==id))
        l = list(res.scalars())
        if l:
            return l[0]
        return None

    @staticmethod
    async def aretrieve(session, id):
        # find a task for this id
        res = await session.execute(select(Task).where(Task.id==id))
        t = res.scalars().first()
        if not t:
            return id, None
        if t.myself_id:
            # the id was the workflow id
            return id, t.name
        # try again with the workflow id for the selected task
        id = t.workflow_id
        res = await session.execute(select(Task).where(Task.id==id))
        t = res.scalars().first()
        if not t:
            return id, None
        if t.myself_id:
            # the id was the workflow id
            return id, t.name
        return id, None

    def __str__(self):
        # Summary of execution
        s = f"Workflow {self.me.name!r} is in state {self.status!r:20} status is {self.me.status.name:10} @ {self.me.updated_ts.isoformat('T','milliseconds')}\n" + indent('\n'.join([str(t) for t in self.tasks]), '  - ')
        if self.me.output or self.me.status==ExecStatus.DONE:
            s += f"\n  => {self.me.output!r}"
        return s

    def to_dict(w):
        return dict(
                id=w.id,
                status=w.status,
                priority=w.priority,
                context=w.context,
                me= w.me.to_dict(),
                tasks=[t.to_dict() for t in w.tasks]
            )

    def get_stack(self):
        return self.tasks[:]

    def add_task(self, id, name, input_args, input_kw):
        t = Task(
            id=id,
            name=name,
            input_args=input_args,
            input_kw=input_kw,
            output=None,
            exception=None,
            created_ts=datetime.datetime.now().astimezone(),
            updated_ts=datetime.datetime.now().astimezone(),
            )
        t.status = ExecStatus.EXECUTING
        self.tasks.append(t)
        self.me.updated_ts = datetime.datetime.now().astimezone()
        logging.debug(f"New task {t.name!r} created")
        return t

    def set_me_input(self, args, kw):
        if len(self.tasks)==0:
            self.me.input_args = args
            self.me.input_kw = kw
            self.me.updated_ts = datetime.datetime.now().astimezone()

    def set_me_output(self, output, status, context):
        self.me.output = output
        self.me.status = ExecStatus.DONE
        self.me.updated_ts = datetime.datetime.now().astimezone()
        self.status = status
        self.context = context
        logging.debug(f"Workflow {self.me.name!r} was successfully executed")
        return True

    def set_me_exception(self, exc, status, context):
        if isinstance(exc, aiohttp.ClientResponseError):
            exc.history = ()
            exc.headers = None
        try:
            tmp = pickle.dumps(exc)
        except Exception:
            exc = Exception(str(exc))
        self.me.exception = exc
        self.me.status = ExecStatus.EXCEPTION
        self.me.updated_ts = datetime.datetime.now().astimezone()
        self.status = status
        self.context = context
        logging.debug(f"Workflow {self.me.name!r} raised exception {exc}")
        return exc

    def set_me_error(self, exc):
        if isinstance(exc, aiohttp.ClientResponseError):
            exc.history = ()
            exc.headers = None
        try:
            tmp = pickle.dumps(exc)
        except Exception:
            exc = Exception(str(exc))
        self.me.exception = exc
        self.me.status = ExecStatus.ERROR
        self.me.updated_ts = datetime.datetime.now().astimezone()
        logging.debug(f"Workflow {self.me.name!r} could not be executed due to exception {exc}")
        return exc

    def set_me_status1(self, me_status: ExecStatus):
        self.me.updated_ts = datetime.datetime.now().astimezone()
        self.me.status = me_status
        logging.debug(f"Workflow {self.me.name!r} set to status {me_status}")

    def set_me_status2(self, me_status: ExecStatus, status, context):
        self.me.updated_ts = datetime.datetime.now().astimezone()
        self.me.status = me_status
        self.status = status
        self.context = context
        logging.debug(f"Workflow {self.me.name!r} set to status {me_status}")

    def set_task_output(self, output, status=None):
        t = self.tasks[-1]
        t.output = output
        t.status = ExecStatus.DONE
        t.updated_ts = datetime.datetime.now().astimezone()
        t.owner = None
        self.me.updated_ts = datetime.datetime.now().astimezone()
        if status is not None:
            self.me.status = status
        logging.debug(f"Task {t.name!r} was successfully executed")
        return True

    def set_task_exception(self, exc):
        if isinstance(exc, aiohttp.ClientResponseError):
            exc.history = ()
            exc.headers = None
        try:
            tmp = pickle.dumps(exc)
        except Exception:
            exc = Exception(str(exc))
        t = self.tasks[-1]
        t.exception = exc
        t.status = ExecStatus.EXCEPTION
        t.owner = None
        t.updated_ts = datetime.datetime.now().astimezone()
        self.me.updated_ts = datetime.datetime.now().astimezone()
        logging.debug(f"Task {t.name!r} raised exception {exc}")
        return exc

    def set_task_status(self, status: ExecStatus):
        t = self.tasks[-1]
        t.updated_ts = datetime.datetime.now().astimezone()
        t.status = status

    def task_retry(self, status=None):
        t = self.tasks[-1]
        if t.status in [ExecStatus.EXCEPTION]:
            del self.tasks[-1]
            self.me.updated_ts = datetime.datetime.now().astimezone()
            if status is not None:
                self.me.status = status
            return True
        return False

    def task_restart(self):
        t = self.tasks[-1]
        if t.status in [ExecStatus.EXECUTING]:
            t.status = ExecStatus.READY
            t.updated_ts = datetime.datetime.now().astimezone()
            self.me.updated_ts = datetime.datetime.now().astimezone()
            return True
        return False

    def task_lock(self, owner):
        t = self.tasks[-1]
        if t.status in [ExecStatus.SUSPENDED]:
            t.status = ExecStatus.LOCKED
            t.updated_ts = datetime.datetime.now().astimezone()
            t.owner = owner
            self.me.updated_ts = datetime.datetime.now().astimezone()
            return True
        return False

    def task_release(self, owner):
        t = self.tasks[-1]
        if t.status in [ExecStatus.LOCKED] and (owner is None or t.owner==owner):
            t.status = ExecStatus.SUSPENDED
            t.updated_ts = datetime.datetime.now().astimezone()
            t.owner = None
            self.me.updated_ts = datetime.datetime.now().astimezone()
            return True
        return False

    def task_abort(self, status=None):
        t = self.tasks[-1]
        if t.status in [ExecStatus.SUSPENDED, ExecStatus.EXCEPTION]:
            t.status = ExecStatus.ABORTED
            t.updated_ts = datetime.datetime.now().astimezone()
            t.owner = ""
            self.me.updated_ts = datetime.datetime.now().astimezone()
            if status is not None:
                self.me.status = status
            return True
        return False

class WorkflowLock(Base):
    __tablename__ = 'WORKFLOW_LOCK'
    id: Mapped[str] = mapped_column(sa.String(100), primary_key=True)

    @staticmethod
    async def lock(session):
        s = await session.scalars(
            select(WorkflowLock)
            .where(WorkflowLock.id == "1")
            .with_for_update())
        obj = s.first()
        if obj is None:
            o = WorkflowLock(id="1")
            session.add(o)
            return False
        return True
    
# [---CUSTO---]



def _load_custo():
    pass


def setup():
    _load_custo()
    if orchestrator.args and orchestrator.args.database_url:
        # setup the database engine
        # See https://docs.sqlalchemy.org/en/20/core/engines.html#database-urls
        engine = create_engine(orchestrator.args.database_url, echo=False)
        aengine = create_async_engine(orchestrator.args.database_url.replace('psycopg2', 'asyncpg').replace('sqlite', 'sqlite+aiosqlite'), echo=False)
        if not orchestrator.args.dont_create_schema:
            Base.metadata.create_all(engine)
        logging.info("DB engine created URL [%s]", orchestrator.args.database_url)
        orchestrator.engine = engine
        orchestrator.aengine = aengine

def dump_sql(sql, *multiparams, **params):
    print(sql.compile(dialect=orchestrator.engine.dialect))

def dump():
    _load_custo()
    if orchestrator.args and orchestrator.args.database_url:
        # setup the default engine
        engine = create_mock_engine(orchestrator.args.database_url, dump_sql)
        orchestrator.engine = engine
        Base.metadata.create_all(engine)
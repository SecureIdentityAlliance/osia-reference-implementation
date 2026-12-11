import io
import logging
import json
import datetime
from typing import Optional


import notification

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

class Subscription(Base):
    __tablename__ = 'SUBSCRIPTION'
    id: Mapped[str] = mapped_column(primary_key=True)
    topic_id: Mapped[str] = mapped_column(sa.ForeignKey("TOPIC.id"))
    protocol: Mapped[str] = mapped_column(sa.String(100))
    address: Mapped[str] = mapped_column(sa.String(255))
    policy: Mapped[str] = mapped_column(sa.String(20))
    active: Mapped[bool] = mapped_column(sa.Boolean())

    @staticmethod
    def find_by_topic_id(session, topic_id):
        res = session.scalars(select(Subscription).where(Subscription.topic_id==topic_id))
        return list(res)

    @staticmethod
    async def afind_by_topic_id(session, topic_id):
        res = await session.execute(select(Subscription).where(Subscription.topic_id==topic_id))
        return list(res.scalars())

class Topic(Base):
    __tablename__ = 'TOPIC'
    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(sa.String(100))
    subscriptions: Mapped[list[Subscription]] = relationship(cascade="all, delete-orphan", lazy='immediate')

    @staticmethod
    def find_by_name(session, name):
        res = session.scalars(select(Topic).where(Topic.name==name))
        return list(res)

    @staticmethod
    async def afind_by_name(session, name):
        res = await session.execute(select(Topic).where(Topic.name==name))
        return list(res.scalars())

    async def afind_one(session, id):
        res = await session.execute(select(Topic).where(Topic.name==id))
        l = list(res.scalars())
        if l:
            return l[0]
        res = await session.execute(select(Topic).where(Topic.id==id))
        l = list(res.scalars())
        if l:
            return l[0]
        return None

# For logging and resend operations
class Event(Base):
    __tablename__ = 'EVENT'
    id: Mapped[str] = mapped_column(primary_key=True)
    topic: Mapped[str] = mapped_column(sa.String(100))
    subject: Mapped[str] = mapped_column(sa.String(200))
    message: Mapped[Optional[bytes]] = mapped_column(sa.LargeBinary)

# [---CUSTO---]



def _load_custo():
    pass


def setup():
    _load_custo()
    if notification.args and notification.args.database_url:
        # setup the database engine
        # See https://docs.sqlalchemy.org/en/20/core/engines.html#database-urls
        engine = create_engine(notification.args.database_url, echo=False)
        aengine = create_async_engine(notification.args.database_url.replace('psycopg2', 'asyncpg').replace('sqlite', 'sqlite+aiosqlite'), echo=False)
        if not notification.args.dont_create_schema:
            Base.metadata.create_all(engine)
        logging.info("DB engine created URL [%s]", notification.args.database_url)
        notification.engine = engine
        notification.aengine = aengine

def dump_sql(sql, *multiparams, **params):
    print(sql.compile(dialect=notification.engine.dialect))

def dump():
    _load_custo()
    if notification.args and notification.args.database_url:
        # setup the default engine
        engine = create_mock_engine(notification.args.database_url, dump_sql)
        notification.engine = engine
        Base.metadata.create_all(engine)
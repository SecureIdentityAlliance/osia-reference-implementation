import unittest
import datetime
import json
from pprint import pprint

import pytest

import orchestrator.model
from orchestrator.workflow import ExecStatus

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy import select

#_______________________________________________________________________________
class TestNominal(unittest.TestCase):
    def setUp(self):
        self.engine = orchestrator.engine
        orchestrator.model.Base.metadata.drop_all(self.engine)
        orchestrator.model.Base.metadata.create_all(self.engine)

    def tearDown(self):
        self.engine = orchestrator.engine
        orchestrator.model.Base.metadata.drop_all(self.engine)
        orchestrator.model.Base.metadata.create_all(self.engine)

    def test_workflow(self):
        with Session(self.engine) as session:
            w1 = orchestrator.model.Workflow(
                id='0001',
                status="INIT",
                me=orchestrator.model.Task(
                                id='ME_0001',
                                name="TEST",
                                status=ExecStatus.READY,
                            ),
                tasks=[
                    orchestrator.model.Task(
                                id='0001',
                                name="PR.query",
                                output=2,
                                status=ExecStatus.READY,
                                created_ts=datetime.datetime.now().astimezone(),
                                updated_ts=datetime.datetime.now().astimezone(),
                            ),
                ]
            )
            session.add(w1)
            session.commit()

            assert session.query(orchestrator.model.Workflow).count()==1
            assert session.query(orchestrator.model.Task).count()==2

            # Read + update
            w2 = orchestrator.model.Workflow.find_by_id(session, '0001')
            assert w2.me.status == ExecStatus.READY
            w2.me.status = ExecStatus.DONE
            w2.status = "UPDATED"
            w2.tasks.append(
                orchestrator.model.Task(
                            id='0002',
                            name="PR.insert",
                            output=3,
                            status=ExecStatus.READY,
                            created_ts=datetime.datetime.now().astimezone(),
                            updated_ts=datetime.datetime.now().astimezone(),
                        )
            )
            session.commit()

            assert session.query(orchestrator.model.Workflow).count()==1
            assert session.query(orchestrator.model.Task).count()==3
            w3 = orchestrator.model.Workflow.find_by_id(session, '0001')
            assert w3.me.status == ExecStatus.DONE
            assert w3.status == "UPDATED"
            assert len(w3.tasks)==2


            session.delete(w3)
            session.commit()

            assert session.query(orchestrator.model.Workflow).count()==0
            assert session.query(orchestrator.model.Task).count()==0

if __name__ == '__main__':
    unittest.main(argv=['-v'])


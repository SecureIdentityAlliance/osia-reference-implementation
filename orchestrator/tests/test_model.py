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
                state="INIT",
                name="TEST",
                status=ExecStatus.READY,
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
            assert session.query(orchestrator.model.Task).count()==1

            # Read + update
            w2 = orchestrator.model.Workflow.find_by_id(session, '0001')
            assert w2.status == ExecStatus.READY
            w2.status = ExecStatus.DONE
            w2.state = "UPDATED"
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
            session.flush()
            w2.last_id = w2.tasks[-1].id
            session.commit()

            assert session.query(orchestrator.model.Workflow).count()==1
            assert session.query(orchestrator.model.Task).count()==2
            w3 = orchestrator.model.Workflow.find_by_id(session, '0001')
            assert w3.status == ExecStatus.DONE
            assert w3.state == "UPDATED"
            assert w3.last.status == ExecStatus.READY
            assert len(w3.tasks)==2
            w3.last.status = ExecStatus.DONE
            session.commit()

            w4 = orchestrator.model.Workflow.find_by_id(session, '0001')
            assert w4.status == ExecStatus.DONE
            assert w4.state == "UPDATED"
            assert w4.last.status == ExecStatus.DONE
            assert w4.tasks[-1].status == ExecStatus.DONE
            assert len(w4.tasks)==2

            t = w4.add_task("0003", "add_task", [], {})
            session.add(t)
            session.commit()

            w5 = orchestrator.model.Workflow.find_by_id(session, '0001')
            assert w5.status == ExecStatus.DONE
            assert w5.last.status == ExecStatus.EXECUTING
            assert w5.tasks[-1].status == ExecStatus.EXECUTING
            assert len(w5.tasks)==3

            session.delete(w5)
            session.commit()

            assert session.query(orchestrator.model.Workflow).count()==0
            assert session.query(orchestrator.model.Task).count()==0

if __name__ == '__main__':
    unittest.main(argv=['-v'])


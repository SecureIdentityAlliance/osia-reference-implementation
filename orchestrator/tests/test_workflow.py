
import unittest
import logging
import asyncio

import pytest
from sqlalchemy.orm import Session

import orchestrator.workflow
from orchestrator.workflow import ExecStatus, DatabaseProxy, MemoryProxy, WorkflowFactory
from . import testcusto

#_______________________________________________________________________________
class TestNominal(unittest.TestCase):
    def test_standard(self):
        def ProxyFactoryMem():
            return MemoryProxy
        def ProxyFactoryDB():
            return DatabaseProxy
        with Session(orchestrator.engine) as session:
            assert session.query(orchestrator.model.Workflow).count()==0
            assert session.query(orchestrator.model.Task).count()==0
        testcusto.TestACT.ERROR = True
        orchestrator.workflow.ProxyFactory = ProxyFactoryDB
        asyncio.run(self.atest_standard('1'))
        with Session(orchestrator.engine) as session:
            assert session.query(orchestrator.model.Workflow).count()==2
            assert session.query(orchestrator.model.Task).count()==10

        testcusto.TestACT.ERROR = True
        orchestrator.workflow.ProxyFactory = ProxyFactoryMem
        asyncio.run(self.atest_standard('2'))
        # No change in what we have in the db
        with Session(orchestrator.engine) as session:
            assert session.query(orchestrator.model.Workflow).count()==2
            assert session.query(orchestrator.model.Task).count()==10

        # Restore default conf for next tests
        testcusto.TestACT.ERROR = True
        orchestrator.workflow.ProxyFactory = ProxyFactoryDB

    async def atest_standard(self, id):
        b = WorkflowFactory.create("tests.testcusto.TestWKF", id)
        logging.info("TestWKF workflow is starting")
        await b.init(UIN='AAA')
        asyncio.create_task(b.execute())
        await asyncio.sleep(2.0)
        assert b.status=='INSERTED'
        assert len(b.be.tasks)==3
        assert b.be.me.status==ExecStatus.SUSPENDED
        logging.info(f"\n{b}")

        # Result is available
        logging.info("======================")
        logging.info("Verif result is available, resume execution")
        await b.resume('DONE')
        asyncio.create_task(b.execute())
        await asyncio.sleep(2.0)
        assert b.status=='VERIFIED'
        assert len(b.be.tasks)==4
        assert b.be.me.status==ExecStatus.EXCEPTION
        logging.info(f"\n{b}")

        # Retry error
        logging.info("======================")
        logging.info("Fix the error and retry")
        testcusto.TestACT.ERROR = False
        await b.retry()
        asyncio.create_task(b.execute())
        await asyncio.sleep(2.0)
        assert b.status=='TERMINATED'
        assert len(b.be.tasks)==8
        assert b.be.me.status==ExecStatus.DONE
        assert b.be.me.output==10
        logging.info(f"\n{b}")

        logging.info("======================")
        logging.info("Replay everything")
        await b.init(UIN='AAA')
        asyncio.create_task(b.execute())
        await asyncio.sleep(0.5)
        logging.info(f"\n{b}")

        # Retry again
        logging.debug("Retry again, should fail")
        with pytest.raises(Exception):
            await b.retry()

        # Resume again
        logging.debug("Resume again, should fail")
        with pytest.raises(Exception):
            await b.resume("FAILING")

        # Test error at creation
        b = WorkflowFactory.create("tests.testcusto.TestWKF", id+'e')
        logging.info("TestWKF workflow is starting")
        await b.init(UIN='AAA', bad=1)
        asyncio.create_task(b.execute())
        await asyncio.sleep(2.0)
        assert b.be.me.status==ExecStatus.ERROR

if __name__ == '__main__':
    unittest.main(argv=['-v'])

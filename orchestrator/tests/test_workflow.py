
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
            assert session.query(orchestrator.model.Task).count()==8

        testcusto.TestACT.ERROR = True
        orchestrator.workflow.ProxyFactory = ProxyFactoryMem
        asyncio.run(self.atest_standard('2'))
        # No change in what we have in the db
        with Session(orchestrator.engine) as session:
            assert session.query(orchestrator.model.Workflow).count()==2
            assert session.query(orchestrator.model.Task).count()==8

        # Restore default conf for next tests
        testcusto.TestACT.ERROR = True
        orchestrator.workflow.ProxyFactory = ProxyFactoryDB

    async def atest_standard(self, id):
        b = WorkflowFactory.create("testcusto.TestWKF", id)
        logging.info("TestWKF workflow is starting")
        await b.init(UIN='AAA')
        asyncio.create_task(b.execute())
        await asyncio.sleep(2.0)
        assert b.state=='INSERTED'
        assert len(b.be.get_stack())==3
        assert b.be.status==ExecStatus.SUSPENDED
        logging.info(f"\n{b}")

        # Result is available
        logging.info("======================")
        logging.info("Verif result is available, resume execution")
        await b.resume('DONE')
        asyncio.create_task(b.execute())
        await asyncio.sleep(2.0)
        assert b.state=='VERIFIED'
        assert len(b.be.get_stack())==4
        assert b.be.status==ExecStatus.EXCEPTION
        logging.info(f"\n{b}")

        # Retry error
        logging.info("======================")
        logging.info("Fix the error and retry")
        testcusto.TestACT.ERROR = False
        await b.retry()
        asyncio.create_task(b.execute())
        await asyncio.sleep(2.0)
        assert b.state=='TERMINATED'
        assert len(b.be.get_stack())==8
        assert b.be.status==ExecStatus.DONE
        assert b.be.output==10
        logging.info(f"\n{b}")

        logging.info("======================")
        logging.info("Replay everything")
        await b.init(UIN='AAA')
        asyncio.create_task(b.execute())
        await asyncio.sleep(0.5)
        logging.info(f"\n{b}")
        assert b.state=='TERMINATED'

        # Retry again
        logging.debug("Retry again, should fail")
        with pytest.raises(Exception):
            await b.retry()

        # Resume again
        logging.debug("Resume again, should fail")
        with pytest.raises(Exception):
            await b.resume("FAILING")

        # Test error at creation
        b = WorkflowFactory.create("testcusto.TestWKF", id+'e')
        logging.info("TestWKF workflow is starting")
        await b.init(UIN='AAA', bad=1)
        asyncio.create_task(b.execute())
        await asyncio.sleep(2.0)
        assert b.be.status==ExecStatus.ERROR

class TestAbort(unittest.TestCase):
    def test_abort(self):
        def ProxyFactoryMem():
            return MemoryProxy
        def ProxyFactoryDB():
            return DatabaseProxy
        orchestrator.workflow.ProxyFactory = ProxyFactoryDB
        testcusto.TestACT.ERROR = True
        asyncio.run(self.atest_abort1('abort1-1'))
        testcusto.TestACT.ERROR = True
        asyncio.run(self.atest_abort2('abort2-1'))

        orchestrator.workflow.ProxyFactory = ProxyFactoryMem
        testcusto.TestACT.ERROR = True
        asyncio.run(self.atest_abort1('abort1-2'))
        testcusto.TestACT.ERROR = True
        asyncio.run(self.atest_abort2('abort2-2'))

        # Restore default conf for next tests
        testcusto.TestACT.ERROR = True
        orchestrator.workflow.ProxyFactory = ProxyFactoryDB

    async def atest_abort1(self, id):
        b = WorkflowFactory.create("testcusto.TestWKF", id)
        logging.info("TestWKF workflow is starting")
        await b.init(UIN='AAA')
        asyncio.create_task(b.execute())
        await asyncio.sleep(2.0)
        assert b.state=='INSERTED'
        assert len(b.be.get_stack())==3
        assert b.be.status==ExecStatus.SUSPENDED
        logging.info(f"\n{b}")

        # Abort the workflow
        logging.info("======================")
        logging.info("Abort execution")
        await b.abort()
        assert b.state=='INSERTED'
        asyncio.create_task(b.execute())
        await asyncio.sleep(2.0)
        assert b.state=='ABORTED'
        assert len(b.be.get_stack())==3
        assert b.be.status==ExecStatus.DONE # because the abort was caught and managed
        logging.info(f"\n{b}")

    async def atest_abort2(self, id):
        b = WorkflowFactory.create("testcusto.TestWKF", id)
        logging.info("TestWKF workflow is starting")
        await b.init(UIN='AAA')
        asyncio.create_task(b.execute())
        await asyncio.sleep(2.0)
        assert b.state=='INSERTED'
        assert len(b.be.get_stack())==3
        assert b.be.status==ExecStatus.SUSPENDED
        logging.info(f"\n{b}")

        await b.resume('DONE')
        asyncio.create_task(b.execute())
        await asyncio.sleep(2.0)
        assert b.state=='VERIFIED'
        assert len(b.be.get_stack())==4
        assert b.be.status==ExecStatus.EXCEPTION

        # Abort the workflow
        logging.info("======================")
        logging.info("Abort execution")
        await b.abort()
        asyncio.create_task(b.execute())
        await asyncio.sleep(2.0)
        assert b.state=='VERIFIED'             # not changed because not caught
        assert len(b.be.get_stack())==4
        assert b.be.status==ExecStatus.ABORTED # because the abort was NOT caught and managed
        logging.info(f"\n{b}")

if __name__ == '__main__':
    unittest.main(argv=['-v'])

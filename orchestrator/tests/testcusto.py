
import asyncio
import logging
import os
import aiohttp

from orchestrator.workflow import Workflow

#______________________________________________________________________________

# Activities (workflow steps) are standard async functions or methods
# decorated with Workflow.task
class TestACT:
    ERROR = True

    # May include some parameters. Constructor may also init from the configuration (URL, credentials, etc.)
    def __init__(self, url=None):
        self.url = url

    # Activity must be decorated with @task
    @Workflow.task()
    async def query(self, UIN):
        logging.info(f"TestACT.query({UIN})")
        # Intentional error
        await asyncio.sleep(a)
        return []

    @Workflow.task()
    async def verif(self, UIN):
        logging.info(f"TestACT.verif({UIN})")
        raise Workflow.SuspendException()

    @Workflow.task()
    async def insert(self, UIN):
        logging.info(f"TestACT.insert({UIN})")
        await asyncio.sleep(0.5)
        return None

    @Workflow.task(name="sleep")
    async def sleep(self, s):
        logging.info(f"TestACT.sleep({s})")
        await asyncio.sleep(s)
        return None

    @Workflow.task()
    async def test_error(self, i):
        logging.info(f"TestACT.test_error({i})")
        if not TestACT.ERROR:
            # simulate some computation
            await asyncio.sleep(0.1)
            return i
        # Intentional error
        await asyncio.sleep(a)

    @Workflow.task()
    async def test_call(self, UIN, data, transaction_id):
        logging.info(f"[{transaction_id}] test_call: UIN {UIN!r}, data {data!r}")
        async with aiohttp.ClientSession() as session:
            async with session.post(self.url+UIN,
                                    json=data,
                                    params={'transactionId': transaction_id}, ssl=False) as resp:
                if resp.status == 200:
                    return await resp.json()
                try:
                    error = await resp.text()
                except:
                    error = ""
                logging.error("TestACT::test_call error %d with url %s: %s", resp.status, resp.real_url, error)
                raise Exception("Could not execute test_call:\n" + error)

@Workflow.workflow(name="testcusto.TestWKF")
class TestWKF(Workflow):
    async def run(self, UIN):
        self.status = 'INIT'

        test_act = TestACT()
        try:
            await test_act.query(UIN)
        except:
            logging.info("Received an exception, ignoring it")
        await test_act.insert(UIN)
        self.status = 'INSERTED'
        try:
            await test_act.verif(UIN)
        except Workflow.AbortException:
            self.status = 'ABORTED'
            return 0
        self.status = 'VERIFIED'
        total = await self.reusable_stuff()
        self.status = 'TERMINATED'
        return total

    async def reusable_stuff(self):
        test_act = TestACT()
        total = 0
        for i in range(5):
            total += await test_act.test_error(i)
        return total

@Workflow.workflow(name="testcusto.Simple")
class Simple(Workflow):
    async def run(self, UIN):
        self.status = 'INIT'

        test_act = TestACT(os.environ['TEST_URL']+'test_call/')
        data = await test_act.test_call(UIN, {"test":0}, self.id)
        await test_act.insert(UIN)
        self.status = 'INSERTED'
        self.context = dict(UIN=UIN)

        ret = await test_act.verif(UIN)
        self.status = 'TERMINATED'
        return ret

@Workflow.workflow(name="testcusto.SimpleWithError")
class SimpleWithError(Workflow):
    async def run(self, UIN):
        self.status = 'INIT'

        test_act = TestACT(os.environ['TEST_URL']+'test_call/')
        data = await test_act.test_call(UIN, {"test":0}, self.id)
        await test_act.insert(UIN)
        self.status = 'INSERTED'

        await test_act.test_error(1)

        self.status = 'TERMINATED'

@Workflow.workflow(name="testcusto.SleepLong")
class SleepLong(Workflow):
    async def run(self):
        self.status = 'INIT'

        test_act = TestACT(os.environ['TEST_URL']+'test_call/')
        await test_act.sleep(3.0)
        self.status = 'TERMINATED'

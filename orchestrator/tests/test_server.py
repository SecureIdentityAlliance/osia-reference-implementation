import unittest
import sys

import requests

# [---CUSTO---]
import time
import logging
from . import testcusto

from orchestrator import server
# [---CUSTO---]

URL = "http://localhost:8080/"

# ______________________________________________________________________________
if __name__ == '__main__':

    if len(sys.argv)>1:
        URL = sys.argv[1]

    class TestOrchestrator(unittest.TestCase):

        @property
        def url(self):
            global URL
            return URL

        # [---CUSTO---]
        # [---CUSTO---]

else:
    from . import TestOrchestrator

def get_ssl_context():
    kw = {}
    kw['verify'] = False
    return kw

# [---CUSTO---]
#_______________________________________________________________________________
class TestNominal(TestOrchestrator):
    def test_api(self):
        data = dict(
            UIN='T01',
        )

        # Nominal case
        with requests.post(self.url+'v1/orchestrator/testcusto.TestWKF/create', json=data, params={'id': 'T01'},**get_ssl_context()) as r:
            assert 200 == r.status_code

        time.sleep(2.0)

        with requests.get(self.url+'v1/orchestrator', **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            logging.debug(res)
            assert len(res) >= 1
            # assert res[0]['status'] == 'INSERTED'
            # assert res[0]['id'] == 'T01'

    def test_resume_by_workflow_id(self):
        data = dict(
            UIN='RES_WKF_ID',
        )

        # Nominal case
        with requests.post(self.url+'v1/orchestrator/testcusto.Simple/create', json=data, **get_ssl_context()) as r:
            assert 200 == r.status_code
            id = r.json()

        time.sleep(2.0)

        with requests.get(self.url+'v1/orchestrator/'+id, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            assert res['status'] == 'INSERTED'
            assert res['me']['status'] == 'SUSPENDED'

        # use workflow id to resume
        with requests.post(self.url+'v1/orchestrator/'+id+'/resume', json="OK", **get_ssl_context()) as r:
            assert 204 == r.status_code
        time.sleep(1.0)

        with requests.get(self.url+'v1/orchestrator/'+id, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            logging.debug(res)
            assert res['me']['status'] == 'DONE'
            assert res['status'] == 'TERMINATED'

        with requests.get(self.url+'v1/orchestrator', params=dict(exec_status='DONE', status='TERMINATED', UIN="RES_WKF_ID"), **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            assert len(res) == 1

        with requests.get(self.url+'v1/orchestrator', params=dict(UIN="RES_WKF_ID"), **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            assert len(res) == 1

    def test_resume_by_task_id(self):
        data = dict(
            UIN='T03',
        )

        # Nominal case
        with requests.post(self.url+'v1/orchestrator/testcusto.Simple/create', json=data, **get_ssl_context()) as r:
            assert 200 == r.status_code
            id = r.json()

        time.sleep(2.0)

        with requests.get(self.url+'v1/orchestrator/'+id, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            assert res['status'] == 'INSERTED'
            assert res['me']['status'] == 'SUSPENDED'

        with requests.post(self.url+'v1/orchestrator/'+'tid'+'/resume', json="OK", **get_ssl_context()) as r:
            assert 404 == r.status_code

        tid = res['tasks'][-1]['id']
        with requests.post(self.url+'v1/orchestrator/'+tid+'/resume', json="OK", **get_ssl_context()) as r:
            assert 204 == r.status_code
        time.sleep(1.0)

        with requests.get(self.url+'v1/orchestrator/'+id, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            logging.debug(res)
            assert res['me']['status'] == 'DONE'
            assert res['status'] == 'TERMINATED'

    def test_bad_workflow_name(self):
        data = dict(
            UIN='T04',
        )

        # Nominal case
        with requests.post(self.url+'v1/orchestrator/missing/create', json=data, **get_ssl_context()) as r:
            assert 404 == r.status_code

    def test_retry(self):
        testcusto.TestACT.ERROR = True
        data = dict(
            UIN='T04',
        )

        # Nominal case
        with requests.post(self.url+'v1/orchestrator/testcusto.SimpleWithError/create', json=data, **get_ssl_context()) as r:
            assert 200 == r.status_code
            id = r.json()

        time.sleep(2.0)
        testcusto.TestACT.ERROR = False

        with requests.get(self.url+'v1/orchestrator/'+id, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            assert res['me']['status'] == 'EXCEPTION'

        with requests.get(self.url+'v1/orchestrator/tasks', params={'status':'EXCEPTION'}, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            logging.debug(res)
            assert len(res)>=1

        with requests.post(self.url+'v1/orchestrator/'+id+'/retry', **get_ssl_context()) as r:
            assert 204 == r.status_code

        time.sleep(1.0)

        with requests.get(self.url+'v1/orchestrator/'+id, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            logging.debug(res)
            assert res['me']['status'] == 'DONE'
            assert res['status'] == 'TERMINATED'
        testcusto.TestACT.ERROR = True

    def test_worker_executing(self):
        server.EXEC_MAX_TIME = 5

        # Nominal case
        with requests.post(self.url+'v1/orchestrator/testcusto.SleepLong/create', json={}, **get_ssl_context()) as r:
            assert 200 == r.status_code
            id = r.json()

        time.sleep(1.0)

        with requests.get(self.url+'v1/orchestrator/'+id, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            logging.debug(f"Updated TS: {res['me']['updated_ts']}")
            assert res['me']['status'] == 'EXECUTING'

        # Kill it
        server.TG.cancel(id)

        # should be restarted in 4s, but not yet finished
        time.sleep(4.0)
        with requests.get(self.url+'v1/orchestrator/'+id, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            logging.debug(f"Updated TS: {res['me']['updated_ts']}")
            assert res['me']['status'] == 'EXECUTING'

        # and finished 3s after (3s = timer duration in the workflow, 1s for execution margin)
        time.sleep(4.0)

        with requests.get(self.url+'v1/orchestrator/'+id, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            logging.debug(f"Updated TS: {res['me']['updated_ts']}")
            assert res['me']['status'] == 'DONE'
            assert res['tasks'][-1]['name'] == 'sleep'

        server.EXEC_MAX_TIME = 3600

    def test_worker_ready(self):
        server.TG_MAX_SIZE = 1

        # Create 3 instances
        with requests.post(self.url+'v1/orchestrator/testcusto.SleepLong/create', json={}, **get_ssl_context()) as r:
            assert 200 == r.status_code
            id1 = r.json()
        with requests.post(self.url+'v1/orchestrator/testcusto.SleepLong/create', json={}, **get_ssl_context()) as r:
            assert 200 == r.status_code
            id2 = r.json()
        with requests.post(self.url+'v1/orchestrator/testcusto.SleepLong/create', json={}, **get_ssl_context()) as r:
            assert 200 == r.status_code
            id3 = r.json()

        time.sleep(2.0)

        s = []
        with requests.get(self.url+'v1/orchestrator/'+id1, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            s.append(res['me']['status'])
        with requests.get(self.url+'v1/orchestrator/'+id2, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            s.append(res['me']['status'])
        with requests.get(self.url+'v1/orchestrator/'+id3, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            s.append(res['me']['status'])
        assert len(s)==3
        s.sort()
        assert s[0]=='EXECUTING'
        assert s[1]=='READY'
        assert s[2]=='READY'

        time.sleep(3.0)
        s = []
        with requests.get(self.url+'v1/orchestrator/'+id1, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            s.append(res['me']['status'])
        with requests.get(self.url+'v1/orchestrator/'+id2, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            s.append(res['me']['status'])
        with requests.get(self.url+'v1/orchestrator/'+id3, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            s.append(res['me']['status'])
        assert len(s)==3
        s.sort()
        assert s[0]=='DONE'
        assert s[1]=='EXECUTING'
        assert s[2]=='READY'

        time.sleep(5.0)
        s = []
        with requests.get(self.url+'v1/orchestrator/'+id1, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            s.append(res['me']['status'])
        with requests.get(self.url+'v1/orchestrator/'+id2, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            s.append(res['me']['status'])
        with requests.get(self.url+'v1/orchestrator/'+id3, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            s.append(res['me']['status'])
        assert len(s)==3
        s.sort()
        assert s[0]=='DONE'
        assert s[1]=='DONE'
        assert s[2]=='DONE'

        server.TG_MAX_SIZE = 1000

    def test_error(self):
        # Nominal case
        with requests.post(self.url+'v1/orchestrator/testcusto.SleepLong/create', json={"missing":"error"}, **get_ssl_context()) as r:
            assert 200 == r.status_code
            id = r.json()

        time.sleep(1.0)

        with requests.get(self.url+'v1/orchestrator/'+id, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            logging.debug(f"Updated TS: {res['me']['updated_ts']}")
            assert res['me']['status'] == 'ERROR'

    def test_ping(self):
        data = dict(
            url=self.url+'ping',
        )

        # Nominal case
        with requests.post(self.url+'v1/orchestrator/Ping/create', json=data, **get_ssl_context()) as r:
            assert 200 == r.status_code
            id = r.json()

        time.sleep(1.0)

        with requests.get(self.url+'v1/orchestrator/'+id, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            assert res['context'] == None

        # use workflow id to resume
        with requests.post(self.url+'v1/orchestrator/'+id+'/resume', json="OK", **get_ssl_context()) as r:
            assert 204 == r.status_code
        time.sleep(1.0)

        with requests.get(self.url+'v1/orchestrator/'+id, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            logging.debug(res)
            assert res['me']['status'] == 'DONE'
            assert res['status'] == 'DONE'
            assert res['context'] == dict(ok=1)

        with requests.delete(self.url+'v1/orchestrator/'+id, **get_ssl_context()) as r:
            assert 204 == r.status_code
        with requests.get(self.url+'v1/orchestrator/'+id, **get_ssl_context()) as r:
            assert 404 == r.status_code

    def test_lock_release(self):
        data = dict(
            url=self.url+'ping',
        )

        # Nominal case
        with requests.post(self.url+'v1/orchestrator/Ping/create', json=data, **get_ssl_context()) as r:
            assert 200 == r.status_code
            id = r.json()

        time.sleep(1.0)

        with requests.get(self.url+'v1/orchestrator/'+id, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            assert res['me']['status'] == 'SUSPENDED'

        # Lock
        with requests.post(self.url+'v1/orchestrator/'+id+'/lock', params=dict(owner="TEST"), **get_ssl_context()) as r:
            assert 204 == r.status_code
        with requests.get(self.url+'v1/orchestrator/'+id, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            assert res['me']['status'] == 'SUSPENDED'
            assert res['tasks'][-1]['status'] == 'LOCKED'
            assert res['tasks'][-1]['owner'] == "TEST"

        # Release with another owner
        with requests.post(self.url+'v1/orchestrator/'+id+'/release', params=dict(owner="TEST_OTHER"), **get_ssl_context()) as r:
            assert 400 == r.status_code
        # Release with correct owner
        with requests.post(self.url+'v1/orchestrator/'+id+'/release', params=dict(owner="TEST"), **get_ssl_context()) as r:
            assert 204 == r.status_code
        with requests.get(self.url+'v1/orchestrator/'+id, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            assert res['me']['status'] == 'SUSPENDED'
            assert res['tasks'][-1]['status'] == 'SUSPENDED'
            assert res['tasks'][-1]['owner'] == None

        # Lock again before resume
        with requests.post(self.url+'v1/orchestrator/'+id+'/lock', params=dict(owner="TEST"), **get_ssl_context()) as r:
            assert 204 == r.status_code

        # use workflow id to resume
        with requests.post(self.url+'v1/orchestrator/'+id+'/resume', json="OK", **get_ssl_context()) as r:
            assert 204 == r.status_code
        time.sleep(1.0)

        with requests.get(self.url+'v1/orchestrator/'+id, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            logging.debug(res)
            assert res['me']['status'] == 'DONE'
            assert res['status'] == 'DONE'
            assert res['context'] == dict(ok=1)

    def test_abort_by_workflow_id(self):
        data = dict(
            UIN='RES_WKF_ID_ABORT',
        )

        # Nominal case
        with requests.post(self.url+'v1/orchestrator/testcusto.Simple/create', json=data, **get_ssl_context()) as r:
            assert 200 == r.status_code
            id = r.json()

        time.sleep(2.0)

        with requests.get(self.url+'v1/orchestrator/'+id, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            assert res['status'] == 'INSERTED'
            assert res['me']['status'] == 'SUSPENDED'

        # use workflow id to abort
        with requests.post(self.url+'v1/orchestrator/'+id+'/abort', **get_ssl_context()) as r:
            assert 204 == r.status_code
        time.sleep(1.0)

        with requests.get(self.url+'v1/orchestrator/'+id, **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            logging.debug(res)
            assert res['me']['status'] == 'ABORTED'
            assert res['tasks'][-1]['status'] == 'ABORTED'
            assert res['status'] == 'INSERTED'

        with requests.get(self.url+'v1/orchestrator', params=dict(exec_status='ABORTED', status='INSERTED'), **get_ssl_context()) as r:
            assert 200 == r.status_code
            res = r.json()
            assert len(res) == 1


# [---CUSTO---]

if __name__ == '__main__':
    unittest.main(argv=['-v'])

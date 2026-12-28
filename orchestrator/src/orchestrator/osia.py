
# A library of OSIA tasks
import datetime
import logging
from functools import wraps
import io
import base64
import asyncio
import PIL.Image

import aiohttp
from orchestrator.workflow import Workflow

class OSIABase:
    def __init__(self, url, ssl=False):
        self.url = url
        if not self.url[-1]=='/':
            self.url += '/'
        self.ssl = ssl

    @Workflow.task("sleep")
    async def sleep(self, sleep):
        await asyncio.sleep(sleep)

logger = logging.getLogger("OSIA")

def log(f):
    @wraps(f)
    async def _log(self, transaction_id, *args, **kw):
        logger.info(f"[{transaction_id}] - Calling {f.__name__}")
        r = await f(self, transaction_id, *args, **kw)
        return r
    return _log

#______________________________________________________________________________
class Enrollment(OSIABase):

    @Workflow.task("Enrollment.readEnrollment")
    @log
    async def readEnrollment(self, transaction_id, enrollment_id):
        async with aiohttp.ClientSession() as session:
            async with session.get(self.url+f"v1/enrollments/{enrollment_id}",
                                    params={'transactionId': transaction_id}) as resp:
                if resp.status == 200:
                    return await resp.json()
                resp.raise_for_status()

    @Workflow.task("Enrollment.findEnrollment")
    @log
    async def findEnrollment(self, transaction_id: str, predicates: list):
        async with aiohttp.ClientSession() as session:
            async with session.post(self.url+f"v1/enrollments",
                                   json=predicates,
                                    params={'transactionId': transaction_id}) as resp:
                if resp.status == 200:
                    return await resp.json()
                if resp.status == 404:
                    return []
                resp.raise_for_status()

    @Workflow.task("Enrollment.deleteEnrollment")
    @log
    async def deleteEnrollment(self, transaction_id: str, enrollment_id: str):
        async with aiohttp.ClientSession() as session:
            async with session.delete(self.url+f"v1/enrollments/{enrollment_id}",
                                    params={'transactionId': transaction_id}) as resp:
                if resp.status == 204:
                    return True
                if resp.status == 404:
                    return False
                resp.raise_for_status()

#______________________________________________________________________________
class DataAccess(OSIABase):

    @Workflow.task("DataAccess.readPersonAttributes")
    async def readPersonAttributes(self, UIN, attributes=["firstName", "lastName"]):
        params = {"attributeNames": attributes}
        async with aiohttp.ClientSession() as session:
            async with session.get(self.url+f"v1/persons/{UIN}",
                                    params=params) as resp:
                if resp.status == 200:
                    return await resp.json()
                resp.raise_for_status()

#______________________________________________________________________________
class UIN(OSIABase):

    @Workflow.task("UIN.generateUIN")
    @log
    async def generateUIN(self, transaction_id, data):
        async with aiohttp.ClientSession() as session:
            async with session.post(self.url+'v1/uin',
                                    json=data,
                                    params={'transactionId': transaction_id}) as resp:
                if resp.status == 200:
                    return await resp.json()
                resp.raise_for_status()

#______________________________________________________________________________
class PR(OSIABase):

    @Workflow.task("PR.createPerson")
    @log
    async def createPerson(self, transaction_id, person_id, data):
        async with aiohttp.ClientSession() as session:
            async with session.post(self.url+f"v1/persons/{person_id}",
                                    json=data,
                                    params={'transactionId': transaction_id}) as resp:
                if resp.status in [201, 409]:
                    return True
                resp.raise_for_status()

    @Workflow.task("PR.deletePerson")
    @log
    async def deletePerson(self, transaction_id: str, person_id: str):
        async with aiohttp.ClientSession() as session:
            async with session.delete(self.url+f"v1/persons/{person_id}",
                                    params={'transactionId': transaction_id}) as resp:
                if resp.status == 204:
                    return True
                if resp.status == 404:
                    return False
                resp.raise_for_status()

    @Workflow.task("PR.createIdentity")
    @log
    async def createIdentity(self, transaction_id, person_id, identity_id, identity, resize_portrait=False):
        if resize_portrait:
            # reduce size of face image
            for face in identity['biometricData']:
                if face['biometricType']=='FACE' and 'image' in face:
                    bdi = base64.b64decode(face['image'])
                    img = PIL.Image.open(io.BytesIO(bdi))
                    img.thumbnail( (300,400) )
                    i = io.BytesIO()
                    img.save(i, 'JPEG')
                    face['image'] = base64.b64encode(i.getbuffer()).decode('latin-1')

        async with aiohttp.ClientSession() as session:
            if identity_id:
                async with session.post(self.url+f"v1/persons/{person_id}/identities/{identity_id}",
                                        json=identity,
                                        params={'transactionId': transaction_id}) as resp:
                    if resp.status in [201, 409]:
                        return identity_id
                    resp.raise_for_status()
            else:
                async with session.post(self.url+f"v1/persons/{person_id}/identities",
                                        json=identity,
                                        params={'transactionId': transaction_id}) as resp:
                    if resp.status in [200]:
                        ret = await resp.json()
                        identity_id = ret['identityId']
                        return identity_id
                    resp.raise_for_status()

    @Workflow.task("PR.defineReference")
    @log
    async def defineReference(self, transaction_id, person_id, identity_id):
        async with aiohttp.ClientSession() as session:
            if identity_id:
                async with session.put(self.url+f"v1/persons/{person_id}/identities/{identity_id}/reference",
                                        params={'transactionId': transaction_id}) as resp:
                    if resp.status in [204]:
                        return True
                    resp.raise_for_status()

    @Workflow.task("PR.readReference")
    @log
    async def readReference(self, transaction_id, person_id):
        async with aiohttp.ClientSession() as session:
            async with session.get(self.url+f"v1/persons/{person_id}/reference",
                                    params={'transactionId': transaction_id}) as resp:
                if resp.status == 200:
                    return await resp.json()
                resp.raise_for_status()

#______________________________________________________________________________
class ABIS(OSIABase):

    @Workflow.task("ABIS.createEncounter")
    @log
    async def createEncounter(self, transaction_id, person_id, encounter_id, encounter):

        async with aiohttp.ClientSession() as session:
            U = "v1/persons"
            if person_id:
                U += f"/{person_id}/encounters"
                if encounter_id:
                    U += f"/{encounter_id}"
            async with session.post(self.url+U,
                                    json=encounter,
                                    params={'transactionId': transaction_id}) as resp:
                if resp.status == 200:
                    return await resp.json()
                resp.raise_for_status()

    @Workflow.task("ABIS.deleteAll")
    @log
    async def deleteAll(self, transaction_id, person_id):
        async with aiohttp.ClientSession() as session:
            async with session.delete(self.url+f"v1/persons/{person_id}",
                                    params={'transactionId': transaction_id}) as resp:
                if resp.status == 204:
                    return True
                if resp.status == 404:
                    return False
                resp.raise_for_status()

#______________________________________________________________________________
class CMS(OSIABase):

    @Workflow.task("CMS.createCredentialRequest")
    @log
    async def createCredentialRequest(self, transaction_id, request_id, request):

        async with aiohttp.ClientSession() as session:
            async with session.post(self.url+f"v1/credentialRequests/{request_id}",
                                    json=request,
                                    params={'transactionId': transaction_id}) as resp:
                if resp.status == 201:
                    return True
                resp.raise_for_status()

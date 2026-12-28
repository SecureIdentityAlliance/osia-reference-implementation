
import os
import copy
import datetime

from orchestrator import osia
from orchestrator.workflow import Workflow

#______________________________________________________________________________
# Workflow for direct insertion of a "parent" enrollment
@Workflow.workflow(name="parentEnrollment")
class parentEnrollment(Workflow):

    async def run(self, transactionId="", source=None, enrollmentId=""):
        transaction_id = transactionId
        enrollment_id = enrollmentId

        # Get data
        enr = osia.Enrollment(os.environ['ENROLLMENT_URL'])
        enrollment = await enr.readEnrollment(transaction_id, enrollment_id)
        if "parentUIN" in enrollment['biographicData']:
            del enrollment['biographicData']['parentUIN']
    
        # Populate context for portal
        self.context = dict(
            firstName=enrollment.get('biographicData', {}).get("firstName",""),
            lastName=enrollment.get('biographicData', {}).get("lastName",""),
        )

        # Generate UIN if needed
        if 'requestData' in enrollment and 'UIN' in enrollment['requestData']:
            uin = enrollment['requestData']['UIN']
        else:
            uin = await osia.UIN(os.environ['UIN_URL']).generateUIN(transaction_id, enrollment.get('biographicData', {}))

        # Populate context for portal
        self.context['UIN'] = uin

        # PR operations
        pr = osia.PR(os.environ['PR_URL'])
        person = {}
        person['status'] = 'ACTIVE'
        person['physicalStatus'] = 'ALIVE'
        await pr.createPerson(transaction_id, uin, person)

        identity = dict(
            status='VALID',
            identityType=enrollment.get('enrollmentType', 'CHILD'),
            galleries=['DEMO'],
            contextualData=enrollment.get('contextualData', dict()),
            biographicData=enrollment['biographicData'],
            biometricData=list(filter(lambda x: x['biometricType']=='FACE', enrollment.get('biometricData', []))),
            documentData=[]
        )

        identity_id = await pr.createIdentity(transaction_id, uin, None, identity, resize_portrait=True)
        await pr.defineReference(transaction_id, uin, identity_id)

        # ABIS operations
        abis = osia.ABIS(os.environ['ABIS_URL'])
        encounter = dict(
            status='ACTIVE',
            encounterType=enrollment.get('enrollmentType', 'CHILD'),
            galleries=['DEMO'],
            contextualData=enrollment.get('contextualData', dict()),
            biographicData={},
            biometricData=enrollment.get('biometricData', []),
        )
        await abis.createEncounter(transaction_id, uin, identity_id, encounter)

        self.status = 'INSERTED'

        # await enr.deleteEnrollment(transaction_id, enrollment_id)

#______________________________________________________________________________
# Workflow for delete of data associated with a UIN
@Workflow.workflow(name="deleteEnrollment")
class deleteEnrollment(Workflow):

    async def run(self, transactionId="", source="", uin=""):
        transaction_id = transactionId
        self.context = {'UIN': uin}

        # Get data
        enr = osia.Enrollment(os.environ['ENROLLMENT_URL'])
        pred = [dict(
            attributeName="UIN",
            operator="=",
            value=uin
        )]
        enrollments = await enr.findEnrollment(transaction_id, pred)

        for enrollment in enrollments:
            await enr.deleteEnrollment(transaction_id, enrollment['enrollmentId'])

        pr = osia.PR(os.environ['PR_URL'])
        await pr.deletePerson(transaction_id, uin)

        abis = osia.ABIS(os.environ['ABIS_URL'])
        await abis.deleteAll(transaction_id, uin)

        self.status = 'DELETED'

#______________________________________________________________________________
# Workflow for child registration and credential creation
@Workflow.workflow(name="liveBirth")
class liveBirth(Workflow):

    async def run(self, transactionId="", source=None, uin="", uin1="", uin2="", enrollmentId=""):
        transaction_id = transactionId
        enrollment_id = enrollmentId

        # Populate context for portal
        self.status = 'STARTED'
        self.context = {}
        self.context['UIN'] = uin

        # Get data from CR, after a short sleep time
        da = osia.DataAccess(os.environ['CR_URL'])
        await da.sleep(2.0)
        child_data = await da.readPersonAttributes(uin, ["firstName", "lastName", "dateOfBirth", "gender"])
        # Populate context for portal
        self.context['firstName'] = child_data["firstName"]
        self.context['lastName'] = child_data["lastName"]

        enr = osia.Enrollment(os.environ['ENROLLMENT_URL'])
        enrollment = await enr.readEnrollment(transaction_id, enrollment_id)

        # PR operations
        pr = osia.PR(os.environ['PR_URL'])
        person = {}
        person['status'] = 'ACTIVE'
        person['physicalStatus'] = 'ALIVE'
        await pr.createPerson(transaction_id, uin, person)

        identity = dict(
            status='VALID',
            identityType=enrollment.get('enrollmentType', 'CHILD'),
            galleries=['DEMO'],
            contextualData=enrollment.get('contextualData', dict()),
            biographicData=child_data,
            biometricData=copy.deepcopy(list(filter(lambda x: x['biometricType']=='FACE', enrollment.get('biometricData', [])))),
            documentData=[]
        )

        identity_id = await pr.createIdentity(transaction_id, uin, None, identity, resize_portrait=True)
        await pr.defineReference(transaction_id, uin, identity_id)

        # ABIS operations
        abis = osia.ABIS(os.environ['ABIS_URL'])
        encounter = dict(
            status='ACTIVE',
            encounterType=enrollment.get('enrollmentType', 'CHILD'),
            galleries=['DEMO'],
            contextualData=enrollment.get('contextualData', dict()),
            biographicData={},
            biometricData=enrollment.get('biometricData', []),
        )
        await abis.createEncounter(transaction_id, uin, identity_id, encounter)

        self.status = 'INSERTED'

        parent_uin = enrollment['biographicData'].get('parentUIN', None)
        if parent_uin:
            parent_identity = await pr.readReference(transaction_id, parent_uin)

        request = dict(
            status='PENDING',
            requestData={
                "priority": 1,
                "credentialProfileId": "ID_CARD",
                "requestType": "FIRST_ISSUANCE",
                "validFromDate": datetime.datetime.now().isoformat(),
                "validToDate": (datetime.datetime.now() + datetime.timedelta(days=4*365+1)).isoformat(),
                "issuingAuthority": "OSIA",
            },
            personId=uin,
            biographicData=child_data,
            biometricData=enrollment.get('biometricData', [])
        )
        if parent_uin:
            request['biographicData']['parent'] = parent_identity['biographicData']
            request['biographicData']['parent']['UIN'] = parent_uin

        cms = osia.CMS(os.environ['CMS_URL'])
        await cms.createCredentialRequest(transaction_id, identity_id, request)
        self.status = 'ISSUED'

        # await enr.deleteEnrollment(transaction_id, enrollment_id)

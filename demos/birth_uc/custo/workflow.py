
import os
import copy
import datetime

from orchestrator import osia
from orchestrator.workflow import Workflow

#______________________________________________________________________________
# Workflow for child registration and credential creation
@Workflow.workflow(name="liveBirth")
class liveBirth(Workflow):

    async def run(self, transactionId="", source=None, uin="", uin1="", uin2=""):
        transaction_id = transactionId

        # Populate context for portal
        self.status = 'STARTED'
        self.context = {}
        self.context['UIN'] = uin

        # Get data
        da = osia.DataAccess(os.environ['CR_URL'])
        child_data = await da.readPersonAttributes(uin, ["firstName", "lastName", "dateOfBirth", "gender", "nationality"])
        # Populate context for portal
        self.context['firstName'] = child_data["firstName"]
        self.context['lastName'] = child_data["lastName"]

        # PR operations
        pr = osia.PR(os.environ['PR_URL'])
        person = {}
        person['status'] = 'ACTIVE'
        person['physicalStatus'] = 'ALIVE'
        await pr.createPerson(transaction_id, uin, person)

        identity = dict(
            status='VALID',
            identityType='CHILD',
            galleries=['DEMO'],
            contextualData={},
            biographicData=child_data,
            biometricData=[],
            documentData=[]
        )

        identity_id = await pr.createIdentity(transaction_id, uin, None, identity)
        await pr.defineReference(transaction_id, uin, identity_id)

        self.status = 'INSERTED'


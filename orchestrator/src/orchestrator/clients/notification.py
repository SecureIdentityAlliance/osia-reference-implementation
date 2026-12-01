
import sys
import asyncio
import argparse
import logging

import aiohttp

logger = logging.getLogger('abis')

#______________________________________________________________________________
async def publish(url, transaction_id, enrollment_id, topic):
    async with aiohttp.ClientSession() as session:
        params = {'subject':'birthEnrollment'}
        async with session.post(url+'v1/topics/'+topic+'/publish', 
                                    params=params,
                                    json=dict(source="EnrollmentServer", enrollmentId=enrollment_id, transactionId=transaction_id),
                                    ) as resp:

            if resp.status == 200:
                res = await resp.text()
                return res
            try:
                error = await resp.text()
            except:
                error = ''
            raise Exception("Could not publish event:\n" + error)

#______________________________________________________________________________
def main(argv):
    parser = argparse.ArgumentParser(description="Notification client")

    parser.add_argument('--url', dest='url',
                        default="http://localhost/notification/",
                        help="URL to reach the notification server")
    parser.set_defaults(func=None)
    subparsers = parser.add_subparsers(title='Operations')

    parser2 = subparsers.add_parser('publish')
    parser2.add_argument('--transaction-id', required=True, dest='transaction_id')
    parser2.add_argument('--enrollment-id', required=True, dest='enrollment_id')
    parser2.add_argument('--topic', default='enrollment', dest='topic')
    parser2.set_defaults(func=publish)

    args = parser.parse_args(argv)
    logging.basicConfig(format='%(asctime)-15s - %(message)s',
                        level=logging.INFO)

    if args.func:
        v = {}
        v.update(vars(args))
        del v['func']
        asyncio.run(args.func(**v))

if __name__=='__main__':
    main(sys.argv[1:])

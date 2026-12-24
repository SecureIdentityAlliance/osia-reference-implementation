
import sys
import json
import time
import logging
import logging.handlers
import configargparse

import orchestrator
import orchestrator.server
import orchestrator.model

# [---CUSTO---]
# Additional imports/global vars
import importlib
# [---CUSTO---]

# _____________________________________________________________________________
class FormatterJSON(logging.Formatter):
    """
    Custom logging formatter to format as JSON the logs
    """
    def formatTime(self, record, datefmt=None):
        ct = self.converter(record.created)
        s = time.strftime("%Y-%m-%dT%H:%M:%S", ct)
        s = '%s.%03d' % (s, record.msecs)
        s += time.strftime("%z", ct)
        return s

    def format(self, record):
        d = dict()
        d['timestamp'] = self.formatTime(record)
        d['logger'] = record.name
        d['thread'] = record.threadName
        d['level'] = record.levelname
        d['message'] = record.getMessage()
        if 'transactionId' in record.__dict__:
            d['transactionId'] = record.transactionId
        # [---CUSTO---]
        # Customization of log content
        # [---CUSTO---]
        s = ''
        if record.exc_info and not record.exc_text:
                record.exc_text = self.formatException(record.exc_info)
        if record.exc_text:
            if not s.endswith("\n"):
                s = s + "\n"
            s = s + record.exc_text
        if record.stack_info:
            if not s.endswith("\n"):
                s = s + "\n"
            s = s + self.formatStack(record.stack_info)
        if s:
            d['stack_trace'] = s
        return json.dumps(d)

# _____________________________________________________________________________
#
# main and command line options
#
# _____________________________________________________________________________
def main(argv=sys.argv[1:]):
    # [---CUSTO---]
    # Preprocessing, for example to ensure backward compatibility
    # [---CUSTO---]

    parser = configargparse.ArgumentParser(description='orchestrator version ' + orchestrator.__version__,
                                           default_config_files=['~/.orchestrator.ini'],
                                           formatter_class=configargparse.ArgumentDefaultsRawHelpFormatter)
    parser.add_argument('--config', is_config_file=True, help='config file path')
    parser.add_argument("--do-not-start", default=False, action='store_true', dest='do_not_start',
                        help="Sanity check of the configuration - NOT FOR PRODUCTION")
    parser.add_argument("-i", "--ip", default='0.0.0.0', dest='ip', env_var='ORCHESTRATOR_IP', help="Listen IP")
    parser.add_argument("-p", "--port", default=8080, dest='port', type=int, env_var='ORCHESTRATOR_PORT', help="Port number")
    parser.add_argument(      "--monitoring-port", default=0, dest='monitoring_port', type=int, env_var='ORCHESTRATOR_MONITORING_PORT', help="Port number used for monitoring services. Default is to used the same port as for business services. When defined, monitoring services are exposed through HTTP.")
    parser.add_argument("-l", "--loglevel", default='INFO', dest='loglevel', env_var='ORCHESTRATOR_LOGLEVEL', help="Log level")
    parser.add_argument("-f", "--logfile", default=None, dest='logfile', env_var='ORCHESTRATOR_LOGFILE', help="Log file")

    parser.add_argument("-M", "--max-size", type=int, dest='input_max_size', env_var='ORCHESTRATOR_INPUT_MAX_SIZE',
                        default=10,
                        help="The buffer maximum size accepted (in MB)")
    parser.add_argument("--conf-directory", dest='conf_directory',
                        env_var='ORCHESTRATOR_CONFIG_DIR',
                        default=['./conf'],
                        action='append',
                        help='Additional directory where configuration will be looked up. Last directory added will be searched first.')

    # arguments used for certificates
    parser.add_argument("--server-certfile", dest='server_certfile', env_var='ORCHESTRATOR_SERVER_CERTFILE',
                        default=None,
                        help='Path to a PEM formatted file containing the certificate identifying\nthis server')
    parser.add_argument("--server-keyfile", dest='server_keyfile', env_var='ORCHESTRATOR_SERVER_KEYFILE',
                        default=None,
                        help='The private key identifying this server.')
    parser.add_argument("--server-keyfile-password", dest='server_keyfile_password',
                        env_var='ORCHESTRATOR_SERVER_KEYFILE_PASSWORD',
                        default=None,
                        help='The password to access the private key')
    parser.add_argument("--server-ca-certfile", dest='server_ca_certfile',
                        env_var='ORCHESTRATOR_SERVER_CA_CERTFILE',
                        default=None,
                        help='Path to a PEM formatted file containing the certificates of the clients for mutual authent')

    # Add arguments for clients
      

    
    
    parser.add_argument(      "--database-url", default="sqlite:///file:testdb?mode=memory&cache=shared&uri=true", dest='database_url', env_var='ORCHESTRATOR_DATABASE_URL', help="String to connect to the database")
    parser.add_argument(      "--dont-create-schema", default=False, action='store_true', dest='dont_create_schema', help="Default is to create the schema in the database when connecting. Use this flag to disable this behavior")
    parser.add_argument(      "--dump-schema", default=False, action='store_true', dest='dump_schema', help="Used to dump the DDL of the database schema")
    

    # [---CUSTO---]
    # Additional arguments

    # custo
    parser.add_argument("--custom-module", dest='custo', env_var='ORCHESTRATOR_CUSTOM_MODULE',
                        default="", type=str,
                        help='Name of a module with the custo to import')

    parser.add_argument("--taskgroup-max-size", dest='tg_max_size', env_var='ORCHESTRATOR_TG_MAX_SIZE',
                        default=1000, type=int,
                        help='The max number of concurrent workflow executed in this instance')
    parser.add_argument("--executing-max-time", dest='exec_max_time', env_var='ORCHESTRATOR_EXEC_MAX_TIME',
                        default=600, type=int,
                        help='The max allowed execution time for a workflow instance, in seconds')
    parser.add_argument("--worker-sleep-time", dest='worker_sleep_time', env_var='ORCHESTRATOR_WORKER_SLEEP_TIME',
                        default=500, type=int,
                        help='The sleep time,in milliseconds, of the worker between two database queries')

    parser.add_argument("--notification-url", dest='notification_url',
                        env_var='ORCHESTRATOR_NOTIFICATION_URL',
                        default='http://localhost:8890/',
                        type=lambda s: s+'/' if s and s[-1]!='/' else s,
                        help='The URL to the notification service')
    parser.add_argument("--my-url", dest='my_url',
                        env_var='ORCHESTRATOR_MY_URL',
                        default='http://orchestrator:8900/',
                        type=lambda s: s+'/' if s and s[-1]!='/' else s,
                        help='The URL to reach me')
    # [---CUSTO---]

    orchestrator.args = parser.parse_args(argv)
    orchestrator.args.conf_directory.reverse()
    # [---CUSTO---]
    # Extra argument processing
    # [---CUSTO---]

    if orchestrator.args.loglevel == 'DEBUG':
        print(parser.format_values())

    # Configure logging
    h = logging.StreamHandler(sys.stdout)
    f = FormatterJSON()
    h.setFormatter(f)
    h.setLevel(logging.getLevelName(orchestrator.args.loglevel))
    logging.basicConfig(force=True,
                        level=logging.getLevelName(orchestrator.args.loglevel),
                        handlers=[h])
    if orchestrator.args.logfile:
        fh = logging.handlers.RotatingFileHandler(orchestrator.args.logfile, maxBytes=1000000, backupCount=20)
        fh.setLevel(logging.getLevelName(orchestrator.args.loglevel))
        fh.setFormatter(f)
        logging.getLogger().addHandler(fh)

    
    if orchestrator.args.dump_schema:
        orchestrator.model.dump()
        return
    orchestrator.model.setup()
    

    # [---CUSTO---]
    # Extra initialization

    if orchestrator.args.custo:
        importlib.import_module(orchestrator.args.custo)
        logging.info('Custo [%s] was loaded', orchestrator.args.custo)

    orchestrator.server.TG_MAX_SIZE = orchestrator.args.tg_max_size
    orchestrator.server.EXEC_MAX_TIME = orchestrator.args.exec_max_time
    orchestrator.server.WORKER_SLEEP_TIME = orchestrator.args.worker_sleep_time/1000.
    # [---CUSTO---]

    logging.info('Starting')
    orchestrator.server.serve()


if __name__ == '__main__':
    main()
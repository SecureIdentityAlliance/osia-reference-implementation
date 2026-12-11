
import sys
import json
import time
import logging
import logging.handlers
import configargparse

import notification
import notification.notification
import notification.model

# [---CUSTO---]
# Additional imports/global vars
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

    parser = configargparse.ArgumentParser(description='notification version ' + notification.__version__,
                                           default_config_files=['~/.notification.ini'],
                                           formatter_class=configargparse.ArgumentDefaultsRawHelpFormatter)
    parser.add_argument('--config', is_config_file=True, help='config file path')
    parser.add_argument("--do-not-start", default=False, action='store_true', dest='do_not_start',
                        help="Sanity check of the configuration - NOT FOR PRODUCTION")
    parser.add_argument("-i", "--ip", default='0.0.0.0', dest='ip', env_var='NOTIFICATION_IP', help="Listen IP")
    parser.add_argument("-p", "--port", default=8080, dest='port', type=int, env_var='NOTIFICATION_PORT', help="Port number")
    parser.add_argument(      "--monitoring-port", default=0, dest='monitoring_port', type=int, env_var='NOTIFICATION_MONITORING_PORT', help="Port number used for monitoring services. Default is to used the same port as for business services. When defined, monitoring services are exposed through HTTP.")
    parser.add_argument("-l", "--loglevel", default='INFO', dest='loglevel', env_var='NOTIFICATION_LOGLEVEL', help="Log level")
    parser.add_argument("-f", "--logfile", default=None, dest='logfile', env_var='NOTIFICATION_LOGFILE', help="Log file")

    parser.add_argument("-M", "--max-size", type=int, dest='input_max_size', env_var='NOTIFICATION_INPUT_MAX_SIZE',
                        default=10,
                        help="The buffer maximum size accepted (in MB)")
    parser.add_argument("--conf-directory", dest='conf_directory',
                        env_var='NOTIFICATION_CONFIG_DIR',
                        default=['./conf'],
                        action='append',
                        help='Additional directory where configuration will be looked up. Last directory added will be searched first.')

    # arguments used for certificates
    parser.add_argument("--server-certfile", dest='server_certfile', env_var='NOTIFICATION_SERVER_CERTFILE',
                        default=None,
                        help='Path to a PEM formatted file containing the certificate identifying\nthis server')
    parser.add_argument("--server-keyfile", dest='server_keyfile', env_var='NOTIFICATION_SERVER_KEYFILE',
                        default=None,
                        help='The private key identifying this server.')
    parser.add_argument("--server-keyfile-password", dest='server_keyfile_password',
                        env_var='NOTIFICATION_SERVER_KEYFILE_PASSWORD',
                        default=None,
                        help='The password to access the private key')
    parser.add_argument("--server-ca-certfile", dest='server_ca_certfile',
                        env_var='NOTIFICATION_SERVER_CA_CERTFILE',
                        default=None,
                        help='Path to a PEM formatted file containing the certificates of the clients for mutual authent')

    # Add arguments for clients
      

    
    
    parser.add_argument(      "--database-url", default="sqlite:///file:testdb?mode=memory&cache=shared&uri=true", dest='database_url', env_var='NOTIFICATION_DATABASE_URL', help="String to connect to the database")
    parser.add_argument(      "--dont-create-schema", default=False, action='store_true', dest='dont_create_schema', help="Default is to create the schema in the database when connecting. Use this flag to disable this behavior")
    parser.add_argument(      "--dump-schema", default=False, action='store_true', dest='dump_schema', help="Used to dump the DDL of the database schema")
    

    # [---CUSTO---]
    # Additional arguments
    parser.add_argument("--redis-url", dest='redis_url',
                        env_var='REDIS_URL',
                        default='redis://localhost:6379/0',
                        help='The URL to the redis service')
    parser.add_argument("--root-url", dest='root_url',
                        env_var='ROOT_URL',
                        default='http://localhost:8080/',
                        type=lambda s: s+'/' if s and s[-1]!='/' else s,
                        help='The URL used to reach this service')
    # [---CUSTO---]

    notification.args = parser.parse_args(argv)
    notification.args.conf_directory.reverse()
    # [---CUSTO---]
    # Extra argument processing
    # [---CUSTO---]

    if notification.args.loglevel == 'DEBUG':
        print(parser.format_values())

    # Configure logging
    h = logging.StreamHandler(sys.stdout)
    f = FormatterJSON()
    h.setFormatter(f)
    h.setLevel(logging.getLevelName(notification.args.loglevel))
    logging.basicConfig(force=True,
                        level=logging.getLevelName(notification.args.loglevel),
                        handlers=[h])
    if notification.args.logfile:
        fh = logging.handlers.RotatingFileHandler(notification.args.logfile, maxBytes=1000000, backupCount=20)
        fh.setLevel(logging.getLevelName(notification.args.loglevel))
        fh.setFormatter(f)
        logging.getLogger().addHandler(fh)

    
    if notification.args.dump_schema:
        notification.model.dump()
        return
    notification.model.setup()
    

    # [---CUSTO---]
    # Extra initialization
    # [---CUSTO---]

    logging.info('Starting')
    notification.notification.serve()


if __name__ == '__main__':
    main()


import logging
import uuid
import inspect
import time

from functools import wraps

from sqlalchemy.orm import Session

import orchestrator
import orchestrator.model
from orchestrator.model import ExecStatus

"""
TODO:
- Services on top of that:
  - lock a suspended task to mark it is being executed
- add priority + ownership (=role) for tasks
"""

# Class used to manage the persistence of the workflow data

# For testing or performance, we store only in memory
class MemoryProxy:
    ALL = {}

    @staticmethod
    def get(id, name):
        if id in MemoryProxy.ALL:
            return MemoryProxy.ALL[id]
        # create a new one, in memory only
        w = orchestrator.model.Workflow(
            id=id
            )
        w.me = orchestrator.model.Task(
            id=id,
            name=name,
        )
        MemoryProxy.ALL[id] = w
        return w

# For production, we store in database and we return a proxy which will add
# the session management in a transparent way
class DatabaseProxy:
    @staticmethod
    def get(id, name):
        with Session(orchestrator.engine) as session:
            w = orchestrator.model.Workflow.find_by_id(session, id)
            if not w and name:
                # create a new one, in memory only
                w = orchestrator.model.Workflow(
                    id=id
                    )
                w.me = orchestrator.model.Task(
                    id=id,
                    name=name,
                )
                session.add(w)
                session.commit()
            if not w:
                raise Exception("Cannot create a new workflow without a name")
            return DatabaseProxy(w)

    def __init__(self, obj):
        self._obj = obj

    def __str__(self):
        return str(self._obj)

    def __getattr__(self, name):
        if name in ['get_stack']:
            # No proxy needed, detached mode acceptable
            return getattr(self._obj, name)
        
        if name in ['add_task']:
            logging.debug(f"Proxying {name}")
            def wrapper(*args, **kw):
                # print(f'wrapper1 - {name}')
                with Session(orchestrator.engine) as session:
                    # reload object - attach to session
                    session.add(self._obj)
                    t = getattr(self._obj, name)(*args, **kw)
                    session.add(t)
                    session.commit()
                    return t
            return wrapper

        if name in ['set_me_input', 'set_me_output', 'set_me_exception', 'set_me_status1', 'set_me_status2', 'set_me_error',
                    'set_task_output', 'set_task_exception', 'set_task_status', 'task_retry', 'task_restart',
                    'task_lock', 'task_release', 'task_abort'
                    ]:
            logging.debug(f"Proxying {name}")
            def wrapper(*args, **kw):
                # print(f'wrapper2 - {name} ({args!r}, {kw!r})')
                with Session(orchestrator.engine) as session:
                    # reload object - attach to session
                    session.add(self._obj)
                    t = getattr(self._obj, name)(*args, **kw)
                    session.add(self._obj)
                    session.commit()
                    return t
            return wrapper

        try:
            return getattr(self._obj, name)
        except:
            return object.__getattribute__(self, name)

def ProxyFactory():
    return DatabaseProxy

class WorkflowFactory:
    ALL = {}

    @staticmethod
    def create(name, *args, **kw):
        t = WorkflowFactory.ALL[name]
        T = t(*args, **kw)
        T._name = name
        return T

    @staticmethod
    def get(name, id):
        t = WorkflowFactory.ALL[name]
        T = t(id)
        T._name = name
        return T

class Workflow:
    """
    Workflow are defined as standard Python class inheriting from this class
    and implementing an async "run" method.

    This method can use any async-compatible utility and must use Workflow.task decorated
    functions or methods to cope with steps which can fail and be retried later, be suspended and resumed, etc.

    Any computation which may yield a different result should be encapsulated in a
    Workflow.task decorated function or method.
    """

    # For async tasks: human tasks, send/receive tasks
    # Execution is interrupted until resume is called
    class SuspendException(Exception):
        pass

    # Workflows in ERROR or SUSPENDED can be 'aborted': the task is aborted
    # and the exception propagated so that any required cleanup can be executed
    class AbortException(Exception):
        pass

    def __init__(self, id):
        # Non-persistent data (temporary or recomputed during replay)
        self._id = id
        self._name = self.__class__.__qualname__
        self._stack = []
        self._start_exec_time = time.monotonic()

        # Workflow attributes, saved when the execution is stopped
        self.status = None
        self.context = None

    # The backend object is managing the persistence of data, i.e. what must support restart, etc.
    def get_be(self):
        return ProxyFactory().get(self._id, self._name)
    be = property(get_be)

    def get_id(self):
        return self._id
    id = property(get_id)

    @property
    def exec_time(self):
        return time.monotonic()-self._start_exec_time
    
    def __str__(self):
        return str(self.be)

    async def init(self, *args, **kw):
        self.be.set_me_input(args, kw)
        
    async def execute(self):
        """
        Execute a workflow definition up to an error or a suspend message.

        Can be called multiple times to resume the execution once the error is fixed or
        the missing information is available.

        Should be executed by an async worker as a future object, for example with:
        asyncio.create_task
        """
        self.be.set_me_status1(ExecStatus.EXECUTING)
        self._stack = self.be.get_stack()
        self._stack.reverse()
        # if error, put the workflow in error
        try:
            res = await self.run(*self.be.me.input_args, **self.be.me.input_kw)
            self.be.set_me_output(res, self.status, self.context)
            return res
        except Workflow.AbortException:
            self.be.set_me_status2(ExecStatus.ABORTED, self.status, self.context)
        except Workflow.SuspendException:
            # Execution is suspended. Will be resumed when task execution output is available
            self.be.set_me_status2(ExecStatus.SUSPENDED, self.status, self.context)
        except Exception as exc:
            if len(self.be.get_stack())==0:
                self.be.set_me_error(exc)
            else:
                self.be.set_me_exception(exc, self.status, self.context)

    async def resume(self, result):
        # after execution was suspended, resume the execution with the expected result
        if self.be.me.status==ExecStatus.SUSPENDED:
            self.be.set_task_output(result, ExecStatus.READY)
            return True
        raise Exception(f"Cannot resume workflow {self.be.me.id} since it is not suspended")

    async def retry(self):
        # in case last task is in error, reset it and retry
        if self.be.me.status in [ExecStatus.EXCEPTION]:
            if self.be.task_retry(ExecStatus.READY):
                return True
            return False
        raise Exception(f"Cannot retry workflow {self.be.me.id} since it is not in error")

    async def restart(self):
        if self.be.me.status in [ExecStatus.EXECUTING]:
            if self.be.task_restart():
                return True
            return False
        raise Exception(f"Cannot restart workflow {self.be.me.id} since it is not executing")

    async def lock(self, owner):
        if self.be.me.status in [ExecStatus.SUSPENDED]:
            if self.be.task_lock(owner):
                return True
            return False
        raise Exception(f"Cannot lock workflow {self.be.me.id}")

    async def release(self, owner):
        if self.be.me.status in [ExecStatus.SUSPENDED]:
            if self.be.task_release(owner):
                return True
            return False
        raise Exception(f"Cannot release workflow {self.be.me.id}")

    async def abort(self):
        if self.be.me.status in [ExecStatus.SUSPENDED, ExecStatus.EXCEPTION]:
            return self.be.task_abort(ExecStatus.READY)
        raise Exception(f"Cannot abort workflow {self.be.me.id}")
        
    # Decorator for async function implementing activities
    # This is managing replay mechanism, error management, suspend/resume,
    # and persistence of execution status
    @staticmethod
    def task(name=None):
        def _dec(f, name=name):
            @wraps(f)
            async def _task(self, *args, **kw):
                wkf = None
                # Extract workflow instance from the stack
                for stack in inspect.stack()[1:]:
                    for k,v in stack[0].f_locals.items():
                        if isinstance(v, Workflow):
                            wkf = v
                            break
                    if wkf:
                        break
                if wkf is None:
                    raise Exception("No workflow found in the stack - task cannot be run")
                # was it already executed? If yes return the previous execution result
                try:
                    o = wkf._stack.pop()
                except IndexError:
                    o = None
                if o:
                    # XXX some sanity checks could be useful: expected task name, parameters, etc.
                    if o.status==ExecStatus.ABORTED:
                        raise Workflow.AbortException()
                    if o.status==ExecStatus.EXCEPTION and o.exception:
                        logging.debug(f"Task already executed, exception was raised -> {o.exception}")
                        raise o.exception
                    if o.status==ExecStatus.DONE:
                        logging.debug(f"Task already executed -> {o.output}")
                        return o.output
                    if len(wkf._stack)!=0:
                        raise Exception("Inconsistent Task Stack")
                    t = o
                    t.status = ExecStatus.EXECUTING
                else:
                    # Create a new task in the stack
                    wkf.be.add_task(
                        id=str(uuid.uuid4()),
                        name=name if name else f.__qualname__,
                        input_args=args,
                        input_kw=kw,
                    )

                # Suspend and wait for end of execution
                try:
                    res = await f(self, *args, **kw)
                    wkf.be.set_task_output(res)
                    return res
                except Workflow.AbortException as exc:
                    wkf.be.set_task_status(ExecStatus.ABORTED)
                    raise exc
                # SuspendException
                except Workflow.SuspendException as exc:
                    # Task is put on hold
                    wkf.be.set_task_status(ExecStatus.SUSPENDED)
                    # and the execution is suspended
                    raise exc
                except Exception as exc:
                    # raise a picklable exception, which could be different from exc
                    e2 = wkf.be.set_task_exception(exc)
                    if e2==exc:
                        raise
                    raise e2

            return _task
        return _dec

    @staticmethod
    def workflow(name=None):
        def _dec(cls, name=name):
            n = name if name else cls.__qualname__
            if n not in WorkflowFactory.ALL:
                WorkflowFactory.ALL[n] = cls
            return cls
        return _dec
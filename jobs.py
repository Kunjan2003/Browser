"""Run slow work off the interface thread and hand the result back to it."""
import threading

import shiboken6
from PySide6.QtCore import QObject, Qt, Signal, Slot

_active = set()


class Job(QObject):
    ready = Signal(object, object)

    def __init__(self, owner, work, done):
        super().__init__()
        self.owner, self.work, self.done = owner, work, done
        self.ready.connect(self.deliver, Qt.ConnectionType.QueuedConnection)

    def run(self):
        try:
            result, error = self.work(), None
        except Exception as problem:  # reported to the user by the callback
            result, error = None, problem
        self.ready.emit(result, error)

    @Slot(object, object)
    def deliver(self, result, error):
        _active.discard(self)
        if shiboken6.isValid(self.owner):
            self.done(result, error)


def start(owner, work, done):
    """Call done(result, error) on the interface thread, unless owner is gone by then."""
    job = Job(owner, work, done)
    _active.add(job)
    threading.Thread(target=job.run, daemon=True).start()
    return job

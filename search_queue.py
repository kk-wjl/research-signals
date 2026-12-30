"""Bound concurrent work in the single-process demo, including duplicate callers."""
from collections import deque
from concurrent.futures import Future
from threading import Condition
from time import monotonic


class SearchBusy(Exception):
    """No more waiting room, or this job waited too long to start."""


class SearchQueue:
    def __init__(self, workers=2, waiting=4, wait_seconds=65, followers=8):
        self.workers = workers
        self.waiting = waiting
        self.wait_seconds = wait_seconds
        self.followers = followers
        self.changed = Condition()
        self.jobs = {}
        self.line = deque()
        self.active = 0
        self.joined = 0

    def run(self, compute, *args, timings=None):
        # Only share the computation. Each visitor writes their own HTTP response
        # and gets their own feedback ID, even when the inputs are identical.
        key = (compute, args)
        start = monotonic()
        with self.changed:
            shared = self.jobs.get(key)
            if shared is not None:
                if self.joined >= self.followers:
                    raise SearchBusy
                self.joined += 1
            else:
                if len(self.jobs) >= self.workers + self.waiting:
                    raise SearchBusy
                job = self.jobs[key] = Future()
                self.line.append(key)
                if not self.changed.wait_for(
                    lambda: self.line[0] == key and self.active < self.workers, self.wait_seconds
                ):
                    if timings is not None:
                        timings["queue"] = monotonic() - start
                    self.line.remove(key)
                    del self.jobs[key]
                    job.set_exception(SearchBusy())
                    self.changed.notify_all()
                    raise SearchBusy
                self.line.popleft()
                self.active += 1
                self.changed.notify_all()
        if shared is not None:
            try:
                return shared.result()
            finally:
                if timings is not None:
                    timings["shared"] = monotonic() - start
                with self.changed:
                    self.joined -= 1
        started = monotonic()
        try:
            result = compute(*args)
            job.set_result(result)
            return result
        except BaseException as error:
            job.set_exception(error)
            raise
        finally:
            if timings is not None:
                timings.update(queue=started - start, compute=monotonic() - started)
            with self.changed:
                self.active -= 1
                del self.jobs[key]
                self.changed.notify_all()

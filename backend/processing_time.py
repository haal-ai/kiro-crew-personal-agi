"""Awake-time deadlines and a temporary, per-call idle-sleep assertion."""
import asyncio
import math
import sys
import time


class ProcessingSuspended(TimeoutError):
    pass


class ProcessingDeadline(TimeoutError):
    pass


def awake_time():
    if sys.platform == 'darwin' and hasattr(time, 'CLOCK_UPTIME_RAW'):
        return time.clock_gettime(time.CLOCK_UPTIME_RAW)
    return time.monotonic()


class AwakeTimer:
    def __init__(self, *, awake=None, wall=None, suspend_threshold=5):
        self.awake=awake or awake_time
        self.wall=wall or time.time
        self.began_awake=self.awake();self.began_wall=self.wall()
        self.suspend_threshold=suspend_threshold

    @property
    def elapsed(self):
        return max(0, self.awake()-self.began_awake)

    @property
    def wall_elapsed(self):
        return max(0, self.wall()-self.began_wall)

    @property
    def suspended_seconds(self):
        return max(0, self.wall_elapsed-self.elapsed)

    def check(self, seconds):
        # Check this even when the native result and timer wake together. A
        # queued result after computer sleep must not bypass the deadline.
        if abs((self.wall()-self.began_wall)-(self.awake()-self.began_awake)) > self.suspend_threshold:
            raise ProcessingSuspended('The computer slept or its clock changed. Progress is saved; resume to continue.')
        if self.elapsed >= seconds:
            raise ProcessingDeadline('AI reached the bounded time allowance')

    async def wait(self, task, stop_event, seconds, *, interval=.5):
        while True:
            self.check(seconds)
            if stop_event.is_set():
                raise TimeoutError('Stopped by user')
            if task.done():
                self.check(seconds)
                return task.result()
            await asyncio.wait((task,), timeout=min(interval,max(.001,seconds-self.elapsed)))

    def measurement(self):
        return {'active_seconds':self.elapsed,'wall_seconds':self.wall_elapsed,
                'suspended_seconds':self.suspended_seconds,'basis':'awake_elapsed'}


class IdleSleepGuard:
    """Keeps idle sleep off only for one bounded call; manual sleep still wins.

    No power preferences are edited. The OS helper expires even if the app dies.
    """
    def __init__(self):
        self.process=None

    async def start(self, seconds):
        if sys.platform != 'darwin':return self
        ttl=max(1,min(180,math.ceil(seconds)+30))
        try:
            self.process=await asyncio.create_subprocess_exec('/usr/bin/caffeinate','-i','-t',str(ttl),
                stdout=asyncio.subprocess.DEVNULL,stderr=asyncio.subprocess.DEVNULL)
        except (OSError,ValueError):
            # The suspend-aware timer still protects the allowance if the host
            # cannot create an idle-sleep assertion.
            self.process=None
        return self

    async def close(self):
        process=self.process;self.process=None
        if process is None:return
        if process.returncode is None:
            try:process.terminate()
            except ProcessLookupError:pass
        try:await asyncio.wait_for(process.wait(),2)
        except asyncio.TimeoutError:
            try:process.kill()
            except ProcessLookupError:pass
            await asyncio.wait_for(process.wait(),2)

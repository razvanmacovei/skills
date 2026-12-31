"""Run the test suite with the wall clock shifted to today HH:MM (the clock keeps ticking): the proof that no test
depends on the hour it runs at (the suite was red before 14:10 once). Not a test itself (no test_ prefix).

usage (cwd = overwatch-ui): python3 tests/fakeclock.py HH:MM [YYYY-MM-DD] [unittest args...]
        e.g. python3 tests/fakeclock.py 00:30 ; python3 tests/fakeclock.py 23:30
Pins time.time / localtime / gmtime / strftime / ctime and datetime.datetime.now/today/utcnow, datetime.date.today
before any test module is imported (server._clock binds time.time at import). File times (os.stat) stay real: a test
that compares a file's mtime with "now" must stamp the file from the same clock. FC_DIR: another start directory.
"""
import datetime as _dt
import os
import sys
import time as _time

hhmm = sys.argv[1]
day = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2][:2] == "20" else None
rest = sys.argv[3:] if day else sys.argv[2:]
base = _dt.datetime.now()
target = _dt.datetime.strptime((day or base.strftime("%Y-%m-%d")) + " " + hhmm, "%Y-%m-%d %H:%M")
OFFSET = target.timestamp() - _time.time()

_real_time, _real_localtime, _real_gmtime, _real_strftime, _real_ctime = (
    _time.time, _time.localtime, _time.gmtime, _time.strftime, _time.ctime)


def fake_time():
    return _real_time() + OFFSET


_time.time = fake_time
_time.time_ns = lambda: int(fake_time() * 1e9)
_time.localtime = lambda secs=None: _real_localtime(fake_time() if secs is None else secs)
_time.gmtime = lambda secs=None: _real_gmtime(fake_time() if secs is None else secs)
_time.strftime = lambda fmt, t=None: _real_strftime(fmt, _real_localtime(fake_time()) if t is None else t)
_time.ctime = lambda secs=None: _real_ctime(fake_time() if secs is None else secs)

RealDT, RealDate = _dt.datetime, _dt.date


class _Meta(type):
    def __instancecheck__(cls, obj):
        return isinstance(obj, cls._real)

    def __subclasscheck__(cls, sub):
        return issubclass(sub, cls._real)


class FakeDT(RealDT, metaclass=_Meta):
    _real = RealDT

    @classmethod
    def now(cls, tz=None):
        return RealDT.fromtimestamp(fake_time(), tz)

    @classmethod
    def today(cls):
        return RealDT.fromtimestamp(fake_time())

    @classmethod
    def utcnow(cls):
        return RealDT.utcfromtimestamp(fake_time())


class FakeDate(RealDate, metaclass=_Meta):
    _real = RealDate

    @classmethod
    def today(cls):
        return RealDT.fromtimestamp(fake_time()).date()


_dt.datetime, _dt.date = FakeDT, FakeDate

print("fake clock: {} (offset {:+.0f} s)".format(_dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), OFFSET),
      file=sys.stderr)
import unittest  # noqa: E402

unittest.main(module=None, argv=["fakeclock", "discover", "-s", os.environ.get("FC_DIR", "tests")] + rest)

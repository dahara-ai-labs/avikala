"""What each of the job store's users may and may not do (C98), checked with
``valkey-cli`` against a server with the users of ``users.acl.template``.

``ALLOWED`` holds, for each user, the commands it is granted, each in a form the
server answers without an error; ``REFUSED`` holds commands outside its rules,
a command it may not run or a key outside its patterns.
"""

import hashlib
import re
from collections.abc import Callable, Sequence

from avikala_kube import kind_secrets

# Runs the lines of commands on one connection as a user, or as no user, and
# answers what valkey-cli prints.
Cli = Callable[[str | None, Sequence[str]], str]

_SCRIPT = "return 1"
_SHA = hashlib.sha1(_SCRIPT.encode(), usedforsecurity=False).hexdigest()
_ERROR = re.compile(r"^(ERR|NOPERM|NOAUTH|WRONGPASS|WRONGTYPE|NOGROUP|OOM)\b", re.M)
_DOCUMENT = "avikala:job:acl:document"

ALLOWED: dict[str, list[list[str]]] = {
    "api": [
        ["PING"],
        ["UNWATCH"],
        ["CLIENT SETINFO LIB-NAME acl"],
        ["INFO memory"],
        [f"SET {_DOCUMENT} x EX 60"],
        [f"GET {_DOCUMENT}"],
        [f"DEL {_DOCUMENT}"],
        ["MULTI", "HSET avikala:job:acl status queued", "EXEC"],
        ["HGETALL avikala:job:acl"],
        ["EXPIRE avikala:job:acl 60"],
        ["XADD avikala:jobs * job_id acl"],
        ["XLEN avikala:jobs"],
        ["XGROUP CREATE avikala:jobs acl-check 0 MKSTREAM"],
        ["XINFO GROUPS avikala:jobs"],
        ["XPENDING avikala:jobs acl-check"],
        ["XLEN avikala:jobs:dead"],
    ],
    "worker": [
        ["PING"],
        ["CLIENT SETINFO LIB-NAME acl"],
        [f"EVAL '{_SCRIPT}' 0"],
        [f"EVALSHA {_SHA} 0"],
        ["SET avikala:job:acl:result x"],
        ["GET avikala:job:acl:result"],
        ["TYPE avikala:job:acl:result"],
        ["DEL avikala:job:acl:result"],
        ["HSET avikala:job:acl status running"],
        ["HGET avikala:job:acl status"],
        ["EXPIRE avikala:job:acl 60"],
        ["XADD avikala:jobs * job_id acl"],
        ["XGROUP CREATE avikala:jobs acl-worker 0 MKSTREAM"],
        ["XINFO GROUPS avikala:jobs"],
        ["XREADGROUP GROUP acl-worker acl COUNT 1 STREAMS avikala:jobs >"],
        ["XINFO CONSUMERS avikala:jobs acl-worker"],
        ["XPENDING avikala:jobs acl-worker"],
        ["XAUTOCLAIM avikala:jobs acl-worker acl 0 0-0 COUNT 1"],
        ["XCLAIM avikala:jobs acl-worker acl 0 0-1 JUSTID"],
        ["XRANGE avikala:jobs - + COUNT 1"],
        ["XACK avikala:jobs acl-worker 0-1"],
        ["XDEL avikala:jobs 0-1"],
        ["XGROUP DELCONSUMER avikala:jobs acl-worker acl"],
    ],
    "keda": [
        ["PING"],
        ["CLIENT SETINFO LIB-NAME acl"],
        ["XLEN avikala:jobs"],
    ],
    "probe": [["PING"]],
    "inspect": [
        ["PING"],
        ["CLIENT SETINFO LIB-NAME acl"],
        ["INFO persistence"],
        ["EXISTS avikala:job:acl"],
        ["TYPE avikala:job:acl"],
        ["TTL avikala:job:acl"],
        ["PTTL avikala:job:acl"],
        [f"STRLEN {_DOCUMENT}"],
        [f"GET {_DOCUMENT}"],
        ["HGET avikala:job:acl status"],
        ["HGETALL avikala:job:acl"],
        ["XLEN avikala:jobs"],
        ["XRANGE avikala:jobs - + COUNT 1"],
        ["XREVRANGE avikala:jobs + - COUNT 1"],
        ["XPENDING avikala:jobs acl-check"],
        ["XINFO STREAM avikala:jobs"],
        ["XINFO GROUPS avikala:jobs"],
        ["XINFO CONSUMERS avikala:jobs acl-check"],
        ["CONFIG GET appendonly"],
        ["ACL LOG 1"],
    ],
}

# Outside every user's commands.
_ALL_REFUSED = ["FLUSHALL", "CONFIG SET maxmemory 0", "KEYS *"]
REFUSED: dict[str, list[str]] = {
    "api": [
        *_ALL_REFUSED,
        "CONFIG GET appendonly",
        "XDEL avikala:jobs 0-1",
        "GET other:key",
        "XADD avikala:jobs:dead * job_id acl",
    ],
    "worker": [
        *_ALL_REFUSED,
        "CONFIG GET appendonly",
        "FLUSHDB",
        "SET other:key x",
    ],
    "keda": [
        *_ALL_REFUSED,
        "CONFIG GET appendonly",
        "XADD avikala:jobs * job_id acl",
        "XLEN avikala:jobs:dead",
    ],
    "probe": [*_ALL_REFUSED, "CONFIG GET appendonly", "XLEN avikala:jobs"],
    "inspect": [
        *_ALL_REFUSED,
        "SET avikala:job:acl x",
        "DEL avikala:job:acl",
        "XDEL avikala:jobs 0-1",
        "GET other:key",
    ],
}

# Takes what the checks leave in the job store out again, as the worker.
CLEAN_UP = (
    "EVAL \"for _, e in ipairs(redis.call('XRANGE', KEYS[1], '-', '+')) do "
    "if e[2][2] == 'acl' then redis.call('XDEL', KEYS[1], e[1]) end end "
    "redis.call('DEL', KEYS[2])\" 2 avikala:jobs avikala:job:acl"
)


def granted(user: str) -> set[str]:
    """The commands the template grants ``user``, as ``xgroup|create``."""
    for line in kind_secrets.TEMPLATE.read_text(encoding="utf-8").splitlines():
        words = line.split()
        if words[:2] == ["user", user]:
            return {word.removeprefix("+") for word in words if word.startswith("+")}
    raise LookupError(user)


def demonstrated(user: str) -> set[str]:
    """The commands that ``ALLOWED`` runs as ``user``, in the template's form."""
    found: set[str] = set()
    for lines in ALLOWED[user]:
        for line in lines:
            words = line.lower().split()
            container = words[0] in ("xinfo", "xgroup", "client", "config", "acl")
            found.add("|".join(words[:2]) if container else words[0])
    return found


def check_users(cli: Cli) -> None:
    """Every user can run each command it is granted, and is refused the
    others."""
    failures: list[str] = []
    for user, checks in ALLOWED.items():
        for lines in checks:
            answer = cli(user, lines)
            if _ERROR.search(answer):
                failures.append(f"{user} {lines}: {answer.strip()}")
    for user, commands in REFUSED.items():
        for command in commands:
            answer = cli(user, [command])
            if not answer.startswith("NOPERM"):
                failures.append(f"{user} was not refused {command}: {answer.strip()}")
    cli("worker", [CLEAN_UP])
    assert failures == []


def check_the_default_user_is_refused(cli: Cli) -> None:
    assert cli(None, ["PING"]).startswith("NOAUTH")
    assert cli(None, ["AUTH default anything"]).startswith("WRONGPASS")

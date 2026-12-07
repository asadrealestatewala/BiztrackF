"""Replace the backend's uvicorn workers with fresh ones, without a gap.

The backend runs as one uvicorn supervisor (the PM2 process) with N worker
processes that share the listening socket. To load new code:

  1. SIGTTIN the supervisor N times: it starts N extra workers, which import
     the new code. Wait until every one of them is accepting connections.
     If they never get there (broken code), remove them again and fail:
     the old workers never stopped, so the site stays up on the old code.
  2. Stop the old workers one at a time (SIGTERM lets in-flight requests
     finish). The supervisor replaces each with a new-code worker; wait until
     the replacement is accepting before stopping the next.
  3. SIGTTOU the supervisor N times to drop the N extra workers again.

At every moment at least N workers are accepting, so requests never wait for
a worker to boot. "Accepting" is read from /proc: a worker is ready once its
event loop watches the shared listening socket.

Usage: python3 roll-backend-workers.py <supervisor pid> <port> [timeout seconds]
Only uses the standard library; Linux only.
"""

import os
import signal
import sys
import time


def listen_inodes(port):
    inodes = set()
    for table in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            with open(table) as fh:
                rows = fh.readlines()[1:]
        except FileNotFoundError:
            continue
        for row in rows:
            cols = row.split()
            # cols[3] == "0A" is TCP_LISTEN.
            if cols[3] == "0A" and int(cols[1].rsplit(":", 1)[1], 16) == port:
                inodes.add(cols[9])
    return inodes


def workers(supervisor):
    found = []
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            with open(f"/proc/{entry}/stat") as fh:
                stat = fh.read()
            ppid = int(stat.rsplit(")", 1)[1].split()[1])
            if ppid != supervisor:
                continue
            with open(f"/proc/{entry}/cmdline", "rb") as fh:
                cmdline = fh.read()
        except (OSError, ValueError, IndexError):
            continue
        if b"multiprocessing.spawn" in cmdline:
            found.append(int(entry))
    return sorted(found)


def is_ready(pid, port):
    inodes = listen_inodes(port)
    socket_fds, epoll_fds = set(), []
    try:
        for fd in os.listdir(f"/proc/{pid}/fd"):
            try:
                link = os.readlink(f"/proc/{pid}/fd/{fd}")
            except OSError:
                continue
            if link.startswith("socket:[") and link[8:-1] in inodes:
                socket_fds.add(fd)
            elif link == "anon_inode:[eventpoll]":
                epoll_fds.append(fd)
        for fd in epoll_fds:
            with open(f"/proc/{pid}/fdinfo/{fd}") as fh:
                for line in fh:
                    if line.startswith("tfd:") and line.split()[1] in socket_fds:
                        return True
    except OSError:
        return False
    return False


def log(msg):
    print(f"[roll-backend] {msg}", flush=True)


def wait_until(predicate, timeout, what):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.5)
    log(f"timed out after {timeout}s waiting for {what}")
    return False


def signal_supervisor(supervisor, sig, times):
    for _ in range(times):
        os.kill(supervisor, sig)
        # The supervisor handles queued signals every 0.5s; space them out so
        # none are merged by the kernel.
        time.sleep(0.7)


def main():
    supervisor = int(sys.argv[1])
    port = int(sys.argv[2])
    timeout = int(sys.argv[3]) if len(sys.argv) > 3 else 120

    old = workers(supervisor)
    if not old:
        log("no workers found under the supervisor")
        return 2
    count = len(old)
    log(f"supervisor {supervisor}, old workers {old}")

    # 1. Start the extra new-code workers and wait for them.
    signal_supervisor(supervisor, signal.SIGTTIN, count)

    def extras_ready():
        extra = [p for p in workers(supervisor) if p not in old]
        return len(extra) >= count and all(is_ready(p, port) for p in extra)

    if not wait_until(extras_ready, timeout, "new workers to start accepting"):
        log("new code did not come up; removing the extra workers, old code keeps serving")
        signal_supervisor(supervisor, signal.SIGTTOU, count)
        return 1
    log(f"new workers ready: {[p for p in workers(supervisor) if p not in old]}")

    # 2. Swap each old worker for a new-code one, one at a time.
    for pid in old:
        before = set(workers(supervisor))
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass

        def replaced():
            now = workers(supervisor)
            fresh = [p for p in now if p not in before]
            return pid not in now and fresh and all(is_ready(p, port) for p in fresh)

        if not wait_until(replaced, timeout, f"worker {pid} to be replaced"):
            # Leave the extra workers running so capacity stays up; the deploy
            # fails loudly and someone can look.
            return 1
        log(f"old worker {pid} replaced")

    # 3. Drop back to the normal worker count.
    signal_supervisor(supervisor, signal.SIGTTOU, count)
    wait_until(lambda: len(workers(supervisor)) == count, 60, "extra workers to stop")
    final = workers(supervisor)
    log(f"done, workers now {final}")
    if any(p in old for p in final):
        log("an old worker is still running")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

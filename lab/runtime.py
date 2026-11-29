"""Own a single Mininet run, from creation to checked cleanup."""

from contextlib import ExitStack, contextmanager
import fcntl
import os
from pathlib import Path
import signal
import subprocess
import time

from lab.profiles import apply_profiles
from lab.topology import build, ensure_available, inspect

LOCK_PATH = Path("/run/lock/projet11-sdn.lock")
CONTROLLER_NAME = "p11-controller"


def verify_clean(catalogue):
    """Check project names without deleting any resources."""
    ensure_available(catalogue)
    nodes = {CONTROLLER_NAME, *(node["id"] for group in ("hosts", "switches") for node in catalogue[group])}
    markers = {f"mininet:{name}" for name in nodes}
    remaining = []
    for process in Path("/proc").iterdir():
        if not process.name.isdigit():
            continue
        try:
            args = (process / "cmdline").read_bytes().decode(errors="replace").split("\0")
        except OSError:
            continue
        if args and Path(args[0]).name == "bash" and markers.intersection(args):
            remaining.append(process.name)
    if remaining:
        raise RuntimeError(f"Mininet node shells still running: {', '.join(remaining)}")


def network_namespace(pid):
    try:
        return Path(f"/proc/{pid}/ns/net").readlink()
    except OSError:
        return None


def namespace_processes(namespaces):
    return {
        int(path.name): namespace
        for path in Path("/proc").iterdir()
        if path.name.isdigit()
        and (namespace := network_namespace(path.name)) in namespaces
    }


def signal_namespace_processes(processes, signum):
    for pid, namespace in processes.items():
        try:
            descriptor = os.pidfd_open(pid)
        except ProcessLookupError:
            continue
        try:
            if network_namespace(pid) == namespace:
                signal.pidfd_send_signal(descriptor, signum)
        except ProcessLookupError:
            pass
        finally:
            os.close(descriptor)


def stop_host_processes(namespaces):
    """Stop detached processes in this run's private host namespaces only."""
    if not namespaces:
        return
    for signum in (signal.SIGTERM, signal.SIGKILL):
        signal_namespace_processes(namespace_processes(namespaces), signum)
        deadline = time.monotonic() + 1
        while remaining := namespace_processes(namespaces):
            if time.monotonic() >= deadline:
                break
            time.sleep(0.05)
        if not remaining:
            return
    raise RuntimeError(f"Processes survived in lab host namespaces: {sorted(remaining)}")


@contextmanager
def active_lab(catalogue, *, use_controller=False):
    """Yield the running network and its nominal inventory to the caller."""
    from mininet.net import Mininet
    from mininet.node import OVSSwitch, RemoteController

    with LOCK_PATH.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError("Another project lab run already holds the lock") from error
        verify_clean(catalogue)
        net = Mininet(controller=None, switch=OVSSwitch, build=False)
        controller = None
        try:
            if use_controller:
                settings = catalogue["controller"]
                controller = net.addController(
                    CONTROLLER_NAME,
                    controller=RemoteController,
                    ip=settings["address"],
                    port=settings["tcp_port"],
                )
            build(net, catalogue)
            net.start()
            inventory = inspect(net, catalogue)
            inventory.update(apply_profiles(net, catalogue))
            if use_controller and not net.waitConnected(timeout=5):
                raise RuntimeError(
                    f"OpenFlow connection not ready on all switches at "
                    f"{settings['address']}:{settings['tcp_port']}"
                )
            yield net, inventory
        finally:
            shells = [
                (node.name, node.shell)
                for node in net.hosts + net.switches + net.controllers
                if node.shell is not None
            ]
            with ExitStack() as handles:
                namespaces = set()
                for host in net.hosts:
                    try:
                        handle = handles.enter_context(Path(f"/proc/{host.pid}/ns/net").open("rb"))
                    except FileNotFoundError:
                        continue
                    namespaces.add(Path(f"/proc/self/fd/{handle.fileno()}").readlink())
                namespaces.discard(network_namespace(os.getpid()))
                try:
                    net.stop()
                finally:
                    try:
                        if controller is not None:
                            controller.terminate()
                    finally:
                        stop_host_processes(namespaces)
            for name, shell in shells:
                try:
                    shell.wait(timeout=2)
                except subprocess.TimeoutExpired as error:
                    raise RuntimeError(f"{name}: Mininet node shell survived cleanup") from error
            verify_clean(catalogue)

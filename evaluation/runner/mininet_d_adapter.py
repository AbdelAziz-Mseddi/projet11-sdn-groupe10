"""Persistent Mininet D adapter for the EVA-02 hook runner.

The runner invokes each hook in a new process.  This module keeps the Mininet
network and the integrated OS-Ken controller in a detached owner process, then
uses a private Unix socket to apply the L24 down/up transitions and stop the
same lab cleanly.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import time

from .scenario import PROFILES, TRAFFIC, intervals

ROOT = Path(__file__).resolve().parents[2]
CATALOGUE = ROOT / "config" / "topology.json"
CONTROLLER_LOG = "controller.log"
LAB_INVENTORY = "lab-inventory.json"
LINK_EVENTS = "lab-link-events.jsonl"
OWNER_STATUS = "mininet-adapter-status.json"
SOCKET_PREFIX = "p11-eva02-"
STARTUP_TIMEOUT_S = 30.0
TERMINATE_REQUESTED = False


def _run_context(env: dict[str, str] | None = None) -> tuple[str, Path, str, dict]:
    env = os.environ if env is None else env
    run_id = env.get("EVAL_RUN_ID") or env.get("P11_RUN_ID")
    raw = env.get("EVAL_RAW_DIR")
    expected_hash = env.get("EVAL_CONFIG_HASH")
    strategy = env.get("EVAL_STRATEGY", "Q")
    if not run_id or not raw or not expected_hash:
        raise RuntimeError("EVA-02 hook environment is missing run_id, raw directory, or config_hash")
    raw_dir = Path(raw).resolve()
    if not raw_dir.is_dir():
        raise RuntimeError(f"EVA-02 raw output directory does not exist: {raw_dir}")
    catalogue = json.loads(CATALOGUE.read_text(encoding="utf-8"))
    actual_hash = "sha256:" + hashlib.sha256(CATALOGUE.read_bytes()).hexdigest()[:16]
    if expected_hash != actual_hash:
        raise RuntimeError(f"plan config_hash {expected_hash} does not match topology {actual_hash}")
    if env.get("P11_RUN_ID") != run_id:
        raise RuntimeError("EVAL_RUN_ID and P11_RUN_ID must identify the same run")
    return run_id, raw_dir, actual_hash, {**catalogue, "_strategy": strategy}


def _socket_path(run_id: str) -> Path:
    digest = hashlib.sha256(run_id.encode("utf-8")).hexdigest()[:16]
    return Path(tempfile.gettempdir()) / f"{SOCKET_PREFIX}{digest}.sock"


def _require_root() -> None:
    if os.geteuid() != 0:
        raise RuntimeError("Run EVA-02 Mininet hooks with sudo /usr/bin/python3")


def prepare() -> None:
    """Check prerequisites and ensure the project lab is clean before t0."""
    _require_root()
    run_id, _, _, catalogue = _run_context()
    from lab.runtime import verify_clean

    verify_clean(catalogue)
    controller = catalogue["controller"]
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        occupied = probe.connect_ex((controller["address"], int(controller["tcp_port"]))) == 0
    finally:
        probe.close()
    if occupied:
        raise RuntimeError(
            f"Controller port {controller['address']}:{controller['tcp_port']} is already in use"
        )
    path = _socket_path(run_id)
    if path.exists():
        try:
            _request(run_id, "status")
        except (OSError, RuntimeError):
            if not path.is_socket():
                raise RuntimeError(f"Refusing to remove non-socket adapter path: {path}")
            path.unlink()
        else:
            raise RuntimeError(f"An EVA-02 Mininet owner is already active for {run_id}")


def start() -> None:
    """Start the controller and one long-lived Mininet owner for this run."""
    _require_root()
    run_id, raw_dir, _, catalogue = _run_context()
    if os.environ.get("EVAL_PROFILE"):
        raise RuntimeError("EVAL_PROFILE must only be present in the inject hook")
    if not os.environ.get("P11_T0_MONOTONIC_S"):
        raise RuntimeError("runner did not provide P11_T0_MONOTONIC_S")
    path = _socket_path(run_id)
    if path.exists():
        raise RuntimeError(f"Adapter socket already exists for {run_id}; run prepare first")

    owner_log = (raw_dir / "mininet-adapter.log").open("ab")
    try:
        process = subprocess.Popen(
            [sys.executable, "-m", "evaluation.runner.mininet_d_adapter", "_serve"],
            cwd=ROOT,
            env={**os.environ, "P11_TOPOLOGY": str(CATALOGUE), "P11_STRATEGY": catalogue["_strategy"]},
            stdin=subprocess.DEVNULL,
            stdout=owner_log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            close_fds=True,
        )
    finally:
        owner_log.close()
    deadline = time.monotonic() + STARTUP_TIMEOUT_S
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Mininet owner exited during startup; inspect {raw_dir / 'mininet-adapter.log'}")
        try:
            response = _request(run_id, "status", timeout=0.5)
        except (OSError, RuntimeError, TimeoutError):
            time.sleep(0.1)
            continue
        if response.get("ready"):
            return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
    raise RuntimeError(f"Mininet/controller startup timed out; inspect {raw_dir / 'mininet-adapter.log'}")


def inject() -> None:
    """Apply the D event: cut L24 while retaining the persistent network."""
    _require_root()
    run_id, _, _, _ = _run_context()
    profile = os.environ.get("EVAL_PROFILE")
    if profile not in PROFILES or (profile != "D" and os.environ.get("P11_CAMPAIGN_TRAFFIC") != "1"):
        raise RuntimeError(f"unsupported injection profile: {profile!r}")
    _request(run_id, "down" if profile == "D" else "inject_traffic", profile=profile)


def recover() -> None:
    """Restore L24 in the same Mininet network."""
    _require_root()
    run_id, _, _, _ = _run_context()
    if os.environ.get("EVAL_PROFILE"):
        raise RuntimeError("EVAL_PROFILE must only be present in the inject hook")
    _request(run_id, "recover")


def stop() -> None:
    """Stop the owner process; its context manager verifies Mininet cleanup."""
    _require_root()
    run_id, raw_dir, _, _ = _run_context()
    status_path = raw_dir / OWNER_STATUS
    socket_path = _socket_path(run_id)
    if not socket_path.exists():
        status = _read_owner_status(status_path)
        if status is None:
            return  # start may have failed before the owner recorded its state.
        if status.get("status") == "failed":
            raise RuntimeError(status.get("error", "Mininet owner failed"))
        if status.get("status") == "completed":
            return
        raise RuntimeError(
            f"Mininet owner socket is missing while owner status is {status.get('status')!r}"
        )
    _request(run_id, "stop", timeout=20.0)
    deadline = time.monotonic() + 20.0
    while time.monotonic() < deadline:
        status = _read_owner_status(status_path)
        if status is not None:
            if status.get("status") == "failed":
                raise RuntimeError(status.get("error", "Mininet owner cleanup failed"))
            if status.get("status") == "completed":
                return
        time.sleep(0.1)
    raise RuntimeError(f"Mininet owner did not finish cleanly; inspect {raw_dir / 'mininet-adapter.log'}")


def _read_owner_status(status_path: Path) -> dict | None:
    try:
        status = json.loads(status_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Mininet owner status is unreadable: {status_path}: {exc}") from exc
    if not isinstance(status, dict) or not isinstance(status.get("status"), str):
        raise RuntimeError(f"Mininet owner status is malformed: {status_path}")
    return status


def _request(run_id: str, command: str, *, timeout: float = 5.0, **fields) -> dict:
    path = _socket_path(run_id)
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.settimeout(timeout)
    try:
        client.connect(str(path))
        client.sendall((json.dumps({"run_id": run_id, "command": command, **fields}) + "\n").encode())
        chunks = bytearray()
        while not chunks.endswith(b"\n"):
            chunk = client.recv(65536)
            if not chunk:
                raise RuntimeError("Mininet owner closed the control socket without a reply")
            chunks.extend(chunk)
    finally:
        client.close()
    response = json.loads(chunks)
    if not response.get("ok"):
        raise RuntimeError(response.get("error", "Mininet adapter command failed"))
    return response


def _append_jsonl(path: Path, value: dict) -> None:
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(value, ensure_ascii=False, allow_nan=False) + "\n")


def _terminate_controller(process: subprocess.Popen, log_path: Path) -> None:
    if process.poll() is not None:
        if process.returncode:
            raise RuntimeError(f"OS-Ken controller exited with status {process.returncode}; inspect {log_path}")
        return
    process.send_signal(signal.SIGTERM)
    try:
        code = process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        code = process.wait(timeout=5)
        raise RuntimeError(f"OS-Ken controller did not stop cleanly (status {code}); inspect {log_path}")
    if code not in (0, -signal.SIGTERM):
        raise RuntimeError(f"OS-Ken controller exited with status {code}; inspect {log_path}")


def _serve() -> None:
    """Private owner process. Mininet and controller share this lifetime."""
    _require_root()
    signal.signal(signal.SIGTERM, _request_termination)
    signal.signal(signal.SIGINT, _request_termination)
    run_id, raw_dir, config_hash, catalogue = _run_context()
    path = _socket_path(run_id)
    status_path = raw_dir / OWNER_STATUS
    _write_status(status_path, "running")
    if path.exists():
        raise RuntimeError(f"Adapter socket already exists: {path}")
    controller_cfg = catalogue["controller"]
    controller_log_path = raw_dir / CONTROLLER_LOG
    controller_env = os.environ.copy()
    controller_env.pop("P11_PROBE_OFFSETS_MS", None)
    offsets = ROOT / "results" / "ctl-02-03" / "calibration.json"
    if offsets.is_file():
        controller_env["P11_PROBE_OFFSETS_MS"] = str(offsets)
    controller_env["P11_REFERENCE_BRANCH"] = "A"
    controller_log = controller_log_path.open("ab", buffering=0)
    controller = subprocess.Popen(
        [sys.executable, "-m", "controller.run", "--strategy", catalogue["_strategy"],
         "--run-id", run_id, "--host", controller_cfg["address"], "--port", str(controller_cfg["tcp_port"])],
        cwd=ROOT,
        env=controller_env,
        stdin=subprocess.DEVNULL,
        stdout=controller_log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
        close_fds=True,
    )
    stop_requested = False
    profile = None
    injection = None
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        capture = os.environ.get("P11_CAPTURE")
        captures = ExitStack()
        if capture:
            _capture(captures, raw_dir, "control", "lo", f"tcp port {int(controller_cfg['tcp_port'])}")
        _wait_for_controller(controller, controller_cfg["address"], int(controller_cfg["tcp_port"]), controller_log_path)
        from lab.runtime import active_lab
        from lab.link_events import set_l24_state
        from evaluation.runner.mininet_d import verify_other_arcs

        with active_lab(catalogue, use_controller=True) as (net, inventory), ExitStack() as cleanup:
            if capture == "links":
                for link_id in ("L24", "L34"):
                    link = next(item for item in catalogue["links"] if item["link_id"] == link_id)
                    _capture(cleanup, raw_dir, link_id, link["endpoints"][0]["interface"], "ip")
            lab_inventory = {
                "run_id": run_id,
                "config_hash": config_hash,
                "ok": True,
                "observed_at_monotonic_s": time.monotonic(),
                **inventory,
            }
            (raw_dir / LAB_INVENTORY).write_text(
                json.dumps(lab_inventory, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            baseline_links = verify_other_arcs(net, catalogue)
            _wait_for_initial_route(raw_dir, run_id, config_hash)
            _start_service_traffic(net, catalogue, raw_dir)
            cleanup.callback(_finish_service_traffic, net, raw_dir)
            receiver = None
            if os.environ.get("P11_CAMPAIGN_TRAFFIC") == "1":
                receiver = _start_campaign_traffic(net, catalogue, raw_dir, cleanup)
            server.bind(str(path))
            os.chmod(path, 0o600)
            server.listen(4)
            server.settimeout(0.5)
            while not stop_requested and not TERMINATE_REQUESTED:
                try:
                    connection, _ = server.accept()
                except socket.timeout:
                    if controller.poll() is not None:
                        raise RuntimeError(f"OS-Ken controller exited with status {controller.returncode}")
                    continue
                with connection:
                    try:
                        request = json.loads(connection.makefile("rb").readline())
                        if request.get("run_id") != run_id:
                            raise RuntimeError("control request has a different run_id")
                        command = request.get("command")
                        response = {"ok": True, "ready": True, "run_id": run_id}
                        if command == "status":
                            pass
                        elif command == "inject_traffic":
                            if profile is not None or request.get("profile") not in PROFILES - {"D"}:
                                raise RuntimeError("duplicate or invalid injection")
                            profile = request["profile"]
                            if profile in TRAFFIC:
                                if receiver is None or receiver.poll() is not None:
                                    raise RuntimeError("h4 UDP receiver is not ready")
                                injection = _start_injection(net, catalogue, raw_dir, profile, cleanup)
                        elif command == "recover" and profile != "D":
                            if profile is None:
                                raise RuntimeError("recover requires an injection")
                            if profile in TRAFFIC:
                                _check_injection(injection, raw_dir, profile)
                        elif command in {"down", "recover"}:
                            profile = "D"
                            state = "down" if command == "down" else "up"
                            receipt = set_l24_state(net, catalogue, state)
                            other_links = verify_other_arcs(net, catalogue)
                            if other_links != baseline_links:
                                raise RuntimeError("non-L24 link inventory changed during the event")
                            receipt["other_links_verified_up"] = other_links
                            _append_jsonl(raw_dir / LINK_EVENTS, {
                                "run_id": run_id,
                                "config_hash": config_hash,
                                "event": f"l24_{state}",
                                "t_monotonic_s": time.monotonic() - float(os.environ["P11_T0_MONOTONIC_S"]),
                                "receipt": receipt,
                            })
                            response["receipt"] = receipt
                        elif command == "stop":
                            stop_requested = True
                        else:
                            raise RuntimeError(f"unknown adapter command: {command!r}")
                    except Exception as error:  # Send failure back to the hook for runner archiving.
                        response = {"ok": False, "error": f"{type(error).__name__}: {error}"}
                    connection.sendall((json.dumps(response, allow_nan=False) + "\n").encode())
            server.close()
            server = None
    finally:
        failure = sys.exc_info()[1]
        cleanup_failure = None
        if server is not None:
            server.close()
        try:
            path.unlink(missing_ok=True)
        finally:
            try:
                _terminate_controller(controller, controller_log_path)
            except Exception as error:
                cleanup_failure = error
            finally:
                controller_log.close()
                captures.close()
        if failure is None and cleanup_failure is None:
            _write_status(status_path, "completed")
        else:
            errors = [failure, cleanup_failure]
            detail = "; ".join(f"{type(error).__name__}: {error}" for error in errors if error)
            _write_status(status_path, "failed", detail)
            if failure is None:
                raise cleanup_failure


def _write_status(path: Path, status: str, error: str | None = None) -> None:
    record = {"status": status, "updated_at_monotonic_s": time.monotonic()}
    if error:
        record["error"] = error
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _wait_for_controller(process: subprocess.Popen, host: str, port: int, log_path: Path) -> None:
    deadline = time.monotonic() + STARTUP_TIMEOUT_S
    while time.monotonic() < deadline and not TERMINATE_REQUESTED:
        if process.poll() is not None:
            raise RuntimeError(f"OS-Ken failed to start (status {process.returncode}); inspect {log_path}")
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.settimeout(0.25)
        try:
            if probe.connect_ex((host, port)) == 0:
                return
        finally:
            probe.close()
        time.sleep(0.1)
    raise RuntimeError(f"OS-Ken did not listen on {host}:{port}; inspect {log_path}")


def _request_termination(_signum, _frame) -> None:
    global TERMINATE_REQUESTED
    TERMINATE_REQUESTED = True


def _wait_for_initial_route(
    raw_dir: Path,
    run_id: str,
    config_hash: str,
    timeout_s: float = STARTUP_TIMEOUT_S,
) -> dict:
    """Wait until the controller has installed the initial h1-h2 service path."""
    results_path = raw_dir / "install-results.jsonl"
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            lines = results_path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            lines = []
        for line in lines:
            try:
                result = json.loads(line)
            except json.JSONDecodeError:
                # The controller may be in the middle of appending this record.
                continue
            paths = result.get("active_paths")
            if (
                result.get("run_id") == run_id
                and result.get("config_hash") == config_hash
                and result.get("flow_id") == "h1-h2"
                and result.get("status") == "SUCCESS"
                and isinstance(result.get("active_generation"), int)
                and result["active_generation"] > 0
                and isinstance(paths, dict)
                and all(isinstance(paths.get(direction), list) and paths[direction]
                        for direction in ("aller", "retour"))
            ):
                return result
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError(
                f"controller did not install an initial h1-h2 route within {timeout_s:g}s; "
                f"inspect {results_path} and {raw_dir / CONTROLLER_LOG}"
            )
        time.sleep(min(0.1, remaining))


def _start_service_traffic(net, catalogue: dict, raw_dir: Path) -> None:
    """Generate the calibrated h1->h2 TCP service flow during the pilot."""
    hosts = {host["id"]: host for host in catalogue["hosts"]}
    client, server = net["h1"], net["h2"]
    address = hosts["h2"]["ipv4_cidr"].split("/")[0]
    server_log = (raw_dir / "iperf-server.log").open("ab", buffering=0)
    client_log = (raw_dir / "iperf-client.json").open("ab", buffering=0)
    duration = float(os.environ.get("EVAL_DURATION_S", "300"))
    campaign = os.environ.get("P11_CAMPAIGN_TRAFFIC") == "1"
    server_process = server.popen(
        ["iperf3", "-s", "-1", "-B", address, *(["-J"] if campaign else [])],
        stdout=server_log, stderr=subprocess.STDOUT,
    )
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if server_process.poll() is not None:
            server_log.close()
            client_log.close()
            raise RuntimeError("iperf3 server exited before the service flow started")
        if server.pexec(["sh", "-c", f"ss -ltn '( sport = :5201 )' | grep -q LISTEN"])[2] == 0:
            break
        time.sleep(0.1)
    else:
        server_process.terminate()
        server_process.wait(timeout=3)
        server_log.close()
        client_log.close()
        raise RuntimeError("iperf3 server did not begin listening on h2")
    t0 = float(os.environ["P11_T0_MONOTONIC_S"])
    remaining = duration - (time.monotonic() - t0)
    traffic_duration = max(1, math.ceil(remaining) if campaign else int(remaining - 3))
    options = (
        ["-u", "-b", os.environ.get("P11_SERVICE_BPS", "2000000"),
         "-l", os.environ.get("P11_SERVICE_PAYLOAD", "1200")]
        if campaign else ["-b", "5M"]
    )
    if campaign:
        now = time.monotonic()
        (raw_dir / "service-clock.json").write_text(json.dumps({
            "t_launch_s": now - t0,
            "wall_t0_s": time.time() - (now - t0),
        }) + "\n")
    client_process = client.popen(
        ["iperf3", "-c", address, "-t", str(traffic_duration), *options, "-J"],
        stdout=client_log,
        stderr=subprocess.STDOUT,
    )
    # Save handles on the Mininet object; it remains in this owner process.
    net._p11_iperf = (server_process, client_process, server_log, client_log)


def _finish_service_traffic(net, raw_dir: Path) -> None:
    traffic = getattr(net, "_p11_iperf", None)
    if traffic is None:
        return
    server_process, client_process, server_log, client_log = traffic
    try:
        try:
            client_code = client_process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            client_process.terminate()
            client_code = client_process.wait(timeout=3)
        if client_code != 0:
            raise RuntimeError(f"iperf3 client exited with status {client_code}")
    finally:
        try:
            # The one-shot server still has to serialize and flush its JSON
            # after the client receives the aggregate results and exits.
            server_process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            _terminate_process(server_process)
        finally:
            server_log.close()
            client_log.close()


def _terminate_process(process: subprocess.Popen, sig: int = signal.SIGTERM) -> None:
    if process.poll() is None:
        process.send_signal(sig)
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)


def _capture(cleanup: ExitStack, raw_dir: Path, name: str, interface: str, packet_filter: str) -> None:
    data = cleanup.enter_context((raw_dir / f"{name}.pcap").open("wb"))
    log_path = raw_dir / f"{name}-capture.log"
    log = cleanup.enter_context(log_path.open("wb"))
    process = subprocess.Popen(
        ["tcpdump", "-n", "-U", "-s", "0", "-i", interface, "-w", "-", packet_filter],
        stdout=data, stderr=log,
    )
    cleanup.callback(_terminate_process, process, signal.SIGINT)
    deadline = time.monotonic() + 3
    while "listening on" not in log_path.read_text(encoding="utf-8", errors="replace"):
        if process.poll() is not None or time.monotonic() >= deadline:
            raise RuntimeError(f"tcpdump failed to start on {interface}; inspect {log_path}")
        time.sleep(0.02)


def _host_address(catalogue: dict, host_id: str) -> str:
    return next(host["ipv4_cidr"].split("/")[0] for host in catalogue["hosts"] if host["id"] == host_id)


def _start_campaign_traffic(net, catalogue: dict, raw_dir: Path, cleanup: ExitStack):
    ready = raw_dir / "h4-udp-ready"
    receiver_log = cleanup.enter_context((raw_dir / "h4-udp.log").open("wb"))
    receiver = net["h4"].popen(
        [sys.executable, "-m", "evaluation.runner.scenario", "receive", _host_address(catalogue, "h4"), str(ready)],
        stdout=receiver_log, stderr=subprocess.STDOUT,
    )
    cleanup.callback(_terminate_process, receiver)
    deadline = time.monotonic() + 3
    while not ready.exists():
        if receiver.poll() is not None or time.monotonic() >= deadline:
            raise RuntimeError("h4 UDP receiver did not bind")
        time.sleep(0.02)

    ping_log = cleanup.enter_context((raw_dir / "service-ping.log").open("wb"))
    ping = net["h1"].popen(
        ["ping", "-n", "-D", "-i", "0.2", _host_address(catalogue, "h2")],
        stdout=ping_log, stderr=subprocess.STDOUT,
    )
    cleanup.callback(_terminate_process, ping, signal.SIGINT)
    return receiver


def _start_injection(net, catalogue: dict, raw_dir: Path, profile: str, cleanup: ExitStack):
    log = cleanup.enter_context((raw_dir / "traffic-injector.log").open("wb"))
    process = net["h3"].popen(
        [sys.executable, "-m", "evaluation.runner.scenario", "send", _host_address(catalogue, "h4"),
         profile, os.environ["P11_T0_MONOTONIC_S"], os.environ["P11_EVENT_START_S"],
         os.environ["P11_EVENT_END_S"], str(raw_dir / "traffic-events.jsonl")],
        stdout=log, stderr=subprocess.STDOUT,
    )
    cleanup.callback(_terminate_process, process)
    return process


def _check_injection(process: subprocess.Popen, raw_dir: Path, profile: str) -> None:
    if process.wait(timeout=3) != 0:
        raise RuntimeError("UDP injection failed; inspect traffic-injector.log")
    receipts = [json.loads(line) for line in (raw_dir / "traffic-events.jsonl").read_text().splitlines()]
    first, last = float(os.environ["P11_EVENT_START_S"]), float(os.environ["P11_EVENT_END_S"])
    schedule = intervals(profile, first, last)
    if len(receipts) != len(schedule):
        raise RuntimeError("missing UDP injection interval")
    for receipt, (start, end) in zip(receipts, schedule, strict=True):
        duration = receipt["t_end_s"] - receipt["t_start_s"]
        offered = 8 * receipt["sent_packets"] * receipt["payload_bytes"] / max(duration, 1e-9)
        if abs(receipt["t_start_s"] - start) > 1 or abs(receipt["t_end_s"] - end) > 1:
            raise RuntimeError("UDP injection interval missed its scheduled boundary")
        if abs(offered / receipt["target_bps"] - 1) > 0.10:
            raise RuntimeError(f"UDP injection rate outside tolerance: {offered:.0f} bit/s")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "start", "inject", "recover", "stop", "_serve"))
    args = parser.parse_args(argv)
    {"prepare": prepare, "start": start, "inject": inject, "recover": recover,
     "stop": stop, "_serve": _serve}[args.action]()


if __name__ == "__main__":
    main()

"""Unit tests for the Docker exec helper. Real `docker` is never invoked —
every call is captured so we can assert on the arguments."""
import subprocess

import docker_exec


class _FakeProc:
    def __init__(self, stdout=b"", stderr=b"", returncode=0, raise_timeout=False):
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode
        self._raise_timeout = raise_timeout
        self.pid = 0
    def communicate(self, timeout=None):
        if self._raise_timeout:
            self._raise_timeout = False
            raise subprocess.TimeoutExpired(cmd="docker", timeout=timeout or 0)
        return self.stdout, self.stderr
    def kill(self):
        pass


def _capture(monkeypatch, popen_impl=None, run_impl=None):
    captured = {"popen": [], "run": []}

    def popen(cmd, stdout=None, stderr=None, env=None):
        captured["popen"].append({"cmd": cmd, "env": env})
        if popen_impl:
            return popen_impl(cmd, env)
        return _FakeProc()

    def run(cmd, **kw):
        captured["run"].append({"cmd": cmd, "kw": kw})
        if run_impl:
            return run_impl(cmd, kw)
        # default: pretend network inspect fails (network does not exist)
        if cmd[:3] == ["docker", "network", "inspect"]:
            return subprocess.CompletedProcess(cmd, 1, b"", b"")
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    monkeypatch.setattr(docker_exec.subprocess, "Popen", popen)
    monkeypatch.setattr(docker_exec.subprocess, "run", run)
    return captured


def test_ensure_network_creates_when_missing(monkeypatch):
    cap = _capture(monkeypatch)
    docker_exec.ensure_network("kbf-agent-net")
    created = [c["cmd"] for c in cap["run"] if c["cmd"][:3] == ["docker", "network", "create"]]
    assert created == [["docker", "network", "create", "--internal", "kbf-agent-net"]]


def test_ensure_network_noop_when_present(monkeypatch):
    cap = _capture(monkeypatch, run_impl=lambda cmd, kw: subprocess.CompletedProcess(cmd, 0, b"", b""))
    docker_exec.ensure_network("kbf-agent-net")
    created = [c["cmd"] for c in cap["run"] if c["cmd"][:3] == ["docker", "network", "create"]]
    assert created == []


def test_run_container_builds_docker_args(monkeypatch, tmp_path):
    cap = _capture(monkeypatch)
    docker_exec.run_container(
        image="img:latest",
        command=["python", "-c", "print(1)"],
        work_dir=tmp_path,
        timeout_seconds=10,
        network="none",
        env_extra={"A": "1"},
        name_prefix="unit",
    )
    cmd = cap["popen"][0]["cmd"]
    assert cmd[0] == "docker"
    assert "--rm" in cmd
    assert "--network" in cmd and "none" in cmd
    assert "--user" in cmd and "1000:1000" in cmd
    assert "--workdir" in cmd and "/workspace" in cmd
    v_idx = cmd.index("-v")
    assert cmd[v_idx + 1].endswith(":/workspace")
    assert "-e" in cmd and "A=1" in cmd
    assert "img:latest" in cmd
    # name has the configured prefix
    name = cmd[cmd.index("--name") + 1]
    assert name.startswith("unit-")


def test_run_container_sanitizes_runner_env(monkeypatch, tmp_path):
    monkeypatch.setenv("GITHUB_TOKEN", "secret-gh")
    monkeypatch.setenv("RUNNER_TOKEN", "secret-runner")
    monkeypatch.setenv("KEEP_ME", "yes")
    cap = _capture(monkeypatch)
    docker_exec.run_container(
        image="img", command=["x"], work_dir=tmp_path,
        timeout_seconds=1, network="none",
    )
    env = cap["popen"][0]["env"]
    assert "GITHUB_TOKEN" not in env
    assert "RUNNER_TOKEN" not in env
    assert env["KEEP_ME"] == "yes"


def test_run_container_timeout_kills_container(monkeypatch, tmp_path):
    def popen_impl(cmd, env):
        return _FakeProc(raise_timeout=True)
    cap = _capture(monkeypatch, popen_impl=popen_impl)
    result = docker_exec.run_container(
        image="img", command=["x"], work_dir=tmp_path,
        timeout_seconds=1, network="none",
    )
    assert result["timed_out"] is True
    assert result["exit_code"] == -1
    killed = [c["cmd"] for c in cap["run"] if c["cmd"][:2] == ["docker", "kill"]]
    assert len(killed) == 1


def test_run_container_result_shape(monkeypatch, tmp_path):
    _capture(monkeypatch, popen_impl=lambda cmd, env: _FakeProc(b"ok", b"", 0))
    r = docker_exec.run_container(
        image="img", command=["x"], work_dir=tmp_path,
        timeout_seconds=1, network="none",
    )
    assert set(r) >= {"exit_code", "stdout", "stderr", "duration_seconds", "timed_out", "container_name"}
    assert r["exit_code"] == 0
    assert r["timed_out"] is False

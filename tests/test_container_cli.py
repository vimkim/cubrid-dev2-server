import fcntl
import hashlib
import json
import os
import pty
import select
import subprocess
import sys
import tempfile
import termios
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "run_dev_containers.py"
FAKE = r'''#!/usr/bin/env python3
import json
import os
import subprocess
import sys

program = os.path.basename(sys.argv[0])
args = sys.argv[1:]
path = os.environ["FAKE_STATE"]
log = os.environ["FAKE_LOG"]
with open(log, "a", encoding="utf-8") as stream:
    stream.write(json.dumps({"program": program, "args": args}) + "\n")
with open(path, encoding="utf-8") as stream:
    state = json.load(stream)

def save():
    with open(path, "w", encoding="utf-8") as stream:
        json.dump(state, stream)

def fail(message):
    print(message, file=sys.stderr)
    sys.exit(1)

failure = os.environ.get("FAKE_FAIL", "")
if program == "sudo":
    if failure == "sudo":
        fail("sudo: a password is required")
    if args[:3] == ["-n", "--", "podman"]:
        command = args[3:]
    elif args[:2] == ["--", "podman"]:
        command = args[2:]
    else:
        fail("expected rootful Podman through sudo")
    if os.environ.get("FAKE_AUTH_NEEDED"):
        if "-n" in args:
            fail("sudo: a password is required")
        terminal = os.open("/dev/tty", os.O_RDWR)
        os.write(terminal, b"[sudo] password: ")
        password = os.read(terminal, 1024)
        os.close(terminal)
        if password != b"test-password\n":
            fail("sudo: authentication failed")
    os.execvp("podman", ["podman"] + command)

def parse_size(value):
    units = {"b": 1, "k": 1024, "m": 1024 ** 2, "g": 1024 ** 3}
    if value[-1:].lower() in units:
        return int(value[:-1]) * units[value[-1:].lower()]
    return int(value)

def parse_limit_flags(argv):
    limits = {}
    if "--memory" in argv:
        limits["memory_bytes"] = parse_size(argv[argv.index("--memory") + 1])
    if "--memory-swap" in argv:
        limits["memory_swap_bytes"] = parse_size(argv[argv.index("--memory-swap") + 1])
    if "--pids-limit" in argv:
        limits["pids_limit"] = int(argv[argv.index("--pids-limit") + 1])
    if "--cpus" in argv:
        limits["nano_cpus"] = int(round(float(argv[argv.index("--cpus") + 1]) * 1_000_000_000))
    return limits

containers = state["containers"]
if program == "podman":
    if args[0] == "ps":
        if failure == "inventory":
            fail("podman inventory failed")
        if failure == "inventory_json":
            print("not json")
        elif failure == "inventory_shape":
            print(json.dumps([{"Id": "broken"}]))
        else:
            print(json.dumps([{"Id": item["id"], "Names": [name]} for name, item in sorted(containers.items())]))
    elif args[0] == "inspect":
        if failure == "inspect":
            fail("podman inspect failed")
        if failure == "inspect_json":
            print("invalid")
        else:
            item = next((value for value in containers.values() if value["id"] == args[-1]), None)
            if item is None:
                fail("unknown container ID")
            container_id = "changed-id" if failure == "inspect_id" else item["id"]
            config = {} if failure == "inspect_labels_missing" else {"Labels": {"spec-hash": item["hash"]} if item["hash"] is not None else None}
            raw_limits = item.get("limits", {})
            host_config = {
                "Memory": raw_limits.get("memory_bytes", 0),
                "MemorySwap": raw_limits.get("memory_swap_bytes", 0),
                "PidsLimit": raw_limits.get("pids_limit", 2048),
                "NanoCpus": raw_limits.get("nano_cpus", 0),
                "CpuPeriod": raw_limits.get("cpu_period", 0),
                "CpuQuota": raw_limits.get("cpu_quota", 0),
            }
            if failure == "inspect_hostconfig_invalid":
                host_config["Memory"] = "bad"
            payload = {"Id": container_id, "State": {"Running": item["running"]}, "Config": config}
            if failure != "inspect_hostconfig_missing":
                payload["HostConfig"] = host_config
            print(json.dumps([payload]))
    elif args[0] == "run":
        if failure == "run":
            fail("creation failed")
        name = args[args.index("--name") + 1]
        if name in containers:
            fail("name is already in use")
        label = args[args.index("--label") + 1]
        containers[name] = {
            "id": "created-" + name,
            "running": True,
            "hash": label.split("=", 1)[1],
            "limits": parse_limit_flags(args),
        }
        save()
        if failure == "run_after_create":
            containers[name]["running"] = False
            save()
            fail("start failed after creation")
        print("bad ID" if failure == "run_bad_id" else "created-" + name)
    elif args[0] == "update":
        name = args[-1]
        if failure == "update" or (failure == "update_delta" and name == "delta"):
            fail("update failed")
        if name not in containers:
            fail("container missing")
        if not containers[name]["running"]:
            fail("container is stopped")
        existing_limits = dict(containers[name].get("limits", {}))
        existing_limits.update(parse_limit_flags(args))
        existing_limits["cpu_period"] = 0
        existing_limits["cpu_quota"] = 0
        containers[name]["limits"] = existing_limits
        save()
        print(containers[name]["id"])
    elif args[0] == "exec":
        if failure == "provision":
            fail("account setup failed")
        name = args[2]
        if name not in containers:
            fail("container missing")
        script = sys.stdin.read()
        result = subprocess.run(["/bin/bash", "-s", "--"] + args[6:], input=script, text=True)
        sys.exit(result.returncode)
    else:
        fail("unexpected podman command")
    sys.exit(0)

if program == "getent":
    sys.exit(0 if args[1] in state["groups"] else 1)
if program == "id":
    sys.exit(0 if args[1] in state["users"] else 1)
if program == "groupadd":
    state["groups"][args[1]] = args[2]
elif program == "useradd":
    state["users"][args[-1]] = {"uid": args[args.index("-u") + 1], "gid": args[args.index("-g") + 1],
                                "shell": args[args.index("-s") + 1]}
elif program == "chpasswd":
    user, password = sys.stdin.read().strip().split(":", 1)
    state["users"][user]["password"] = password
elif program == "usermod":
    state["users"][args[-1]]["wheel"] = True
else:
    fail("unexpected account command")
save()
'''


class ContainerCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="container workflow ")
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.bin = self.directory / "fake bin"
        self.bin.mkdir()
        fake = self.bin / "fake"
        fake.write_text(FAKE, encoding="utf-8")
        fake.chmod(0o755)
        for name in ("sudo", "podman", "getent", "id", "groupadd", "useradd", "chpasswd", "usermod"):
            (self.bin / name).symlink_to(fake)
        self.state_path = self.directory / "state.json"
        self.log_path = self.directory / "calls.jsonl"
        self.write_state({"containers": {}, "groups": {}, "users": {}})
        self.entries = [
            {"name": "alpha", "ip": "192.168.4.101", "user": "alice"},
            {"name": "bravo", "ip": "192.168.4.102", "user": "bob"},
            {"name": "charlie", "ip": "192.168.4.103", "user": "carol"},
            {"name": "delta", "ip": "192.168.4.104", "user": "dave"},
        ]
        self.config = self.directory / "roster with spaces.yaml"
        self.write_config(self.entries)
        self.env = os.environ.copy()
        self.env.update(PATH=str(self.bin) + os.pathsep + self.env["PATH"],
                        FAKE_STATE=str(self.state_path), FAKE_LOG=str(self.log_path))

    def write_state(self, state):
        self.state_path.write_text(json.dumps(state), encoding="utf-8")

    def state(self):
        return json.loads(self.state_path.read_text(encoding="utf-8"))

    def write_config(self, entries):
        self.config.write_text(json.dumps({"containers": entries}), encoding="utf-8")

    def calls(self):
        if not self.log_path.exists():
            return []
        return [json.loads(line) for line in self.log_path.read_text(encoding="utf-8").splitlines()]

    def cli(self, operation, *args, failure=None):
        env = dict(self.env)
        if failure:
            env["FAKE_FAIL"] = failure
        return subprocess.run([sys.executable, str(CLI), operation, "--config", str(self.config), "--json", *args],
                              cwd=ROOT, env=env, stdin=subprocess.DEVNULL, text=True, capture_output=True)

    def recipe(self, operation, *args, failure=None):
        env = dict(self.env)
        if failure:
            env["FAKE_FAIL"] = failure
        return subprocess.run(["just", operation, "--config", str(self.config), "--json", *args],
                              cwd=ROOT, env=env, stdin=subprocess.DEVNULL, text=True, capture_output=True)

    def mutations(self):
        return [call for call in self.calls() if call["program"] == "podman" and call["args"][0] in ("run", "exec", "update")]

    def assert_success(self, process):
        self.assertEqual(process.returncode, 0, process.stderr)
        return json.loads(process.stdout)

    def mixed_state(self):
        desired = hashlib.sha256(json.dumps(self.entries[1], sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        self.write_state({"containers": {
            "bravo": {"id": "stable-bravo", "running": True, "hash": desired},
            "charlie": {"id": "stable-charlie", "running": False, "hash": "old"},
            "delta": {"id": "stable-delta", "running": True, "hash": None},
        }, "groups": {}, "users": {}})

    def test_status_and_plan_report_mixed_state_without_mutation(self):
        self.mixed_state()
        status = self.assert_success(self.cli("status"))
        self.assertEqual((status["schema_version"], status["source"], status["operation"]), (1, "live", "status"))
        self.assertEqual([(row["name"], row["state"], row["declaration"]) for row in status["containers"]], [
            ("alpha", "missing", None), ("bravo", "running", "match"),
            ("charlie", "stopped", "drift"), ("delta", "running", "drift")])
        plan = self.assert_success(self.cli("plan"))
        self.assertEqual([row["action"] for row in plan["containers"]], ["create", "preserve", "preserve", "preserve"])
        self.assertEqual([row["commands"] for row in plan["containers"][1:]], [[], [], []])
        self.assertEqual(self.mutations(), [])
        inspected = [call["args"][-1] for call in self.calls() if call["program"] == "podman" and call["args"][0] == "inspect"]
        self.assertEqual(inspected, ["stable-bravo", "stable-charlie", "stable-delta"] * 2)

    def test_terminal_prompts_for_sudo_and_preserves_provisioning_input(self):
        for operation, prompts in (("status", 1), ("plan", 1), ("apply", 3)):
            with self.subTest(operation=operation):
                master, terminal = pty.openpty()
                self.addCleanup(os.close, master)
                self.addCleanup(os.close, terminal)
                settings = termios.tcgetattr(terminal)
                settings[3] &= ~termios.ECHO
                termios.tcsetattr(terminal, termios.TCSANOW, settings)

                def attach_terminal():
                    os.setsid()
                    fcntl.ioctl(0, termios.TIOCSCTTY, 0)

                process = subprocess.Popen(
                    ["just", operation, "alpha", "--config", str(self.config), "--json"],
                    cwd=ROOT, env=dict(self.env, FAKE_AUTH_NEEDED="1"), stdin=terminal,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                    preexec_fn=attach_terminal)
                self.addCleanup(process.kill)
                os.write(master, b"test-password\n" * prompts)
                stdout, stderr = process.communicate(timeout=10)
                self.assertEqual(process.returncode, 0, stderr)
                self.assertEqual(json.loads(stdout)["operation"], operation)
                self.assertTrue(select.select([master], [], [], 1)[0], "Missing sudo prompt")
                self.assertEqual(os.read(master, 4096).count(b"[sudo] password: "), prompts)
                if operation != "apply":
                    self.assertEqual(self.mutations(), [])
                else:
                    self.assertEqual(self.state()["users"]["alice"]["password"], "changeme")

    def test_without_terminal_sudo_fails_without_prompting_or_mutation(self):
        self.env["FAKE_AUTH_NEEDED"] = "1"
        result = self.cli("plan", "alpha")
        self.assertEqual(result.returncode, 1)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["error"]["code"], "observation_error")
        self.assertIn("sudo: a password is required", result.stderr)
        self.assertNotIn("containers", payload)
        self.assertEqual(self.mutations(), [])

    def test_apply_creates_only_selected_then_preserves_existing(self):
        self.mixed_state()
        before = self.state()["containers"].copy()
        preview = self.assert_success(self.cli("plan", "charlie", "alpha"))
        result = self.assert_success(self.cli("apply", "charlie", "alpha"))
        self.assertEqual([(row["name"], row["outcome"]) for row in result["containers"]],
                         [("alpha", "created"), ("charlie", "preserved")])
        planned = preview["containers"][0]["commands"]
        actual = self.mutations()
        self.assertEqual([call["args"] for call in actual], [command["argv"][4:] for command in planned])
        run = actual[0]["args"]
        self.assertEqual(run, ["run", "-d", "--name", "alpha", "--label", "spec-hash=" + preview["containers"][0]["desired_hash"],
                               "--network", "dev2-net", "--ip", "192.168.4.101", "--hostname", "alpha", "--systemd", "always",
                               "--privileged", "--memory", "64g", "--memory-swap", "64g", "--pids-limit", "4096",
                               "--cpus", "40", "-v", "vol-alpha:/home", "-v", "/sys/fs/cgroup:/sys/fs/cgroup:rw",
                               "localhost/local/r8-systemd:250708-ubi-init"])
        self.assertNotIn("memory.high", " ".join(run))
        self.assertNotIn("--memory-reservation", run)
        state = self.state()
        for name, item in before.items():
            self.assertEqual(state["containers"][name], item)
        self.assertEqual(state["users"]["alice"], {"uid": "11101", "gid": "11101", "shell": "/bin/bash",
                                                   "password": "changeme", "wheel": True})
        self.assertEqual(state["groups"]["11101"], "alice")
        count = len(self.mutations())
        repeated = self.assert_success(self.cli("apply", "--all"))
        self.assertEqual([(row["name"], row["outcome"]) for row in repeated["containers"]],
                         [(name, "preserved") for name in ("alpha", "bravo", "charlie", "delta")])
        self.assertEqual(len(self.mutations()), count)

    def test_existing_numeric_group_is_reused(self):
        state = self.state()
        state["groups"]["11101"] = "shared"
        self.write_state(state)
        self.assert_success(self.cli("apply", "alpha"))
        self.assertEqual(self.state()["groups"]["11101"], "shared")
        self.assertEqual(self.state()["users"]["alice"]["gid"], "11101")
        self.assertNotIn("groupadd", [call["program"] for call in self.calls()])

    def test_scope_errors_precede_subprocesses(self):
        for arguments in ((), ("--all", "alpha"), ("alpha", "alpha"), ("nobody",)):
            with self.subTest(arguments=arguments):
                result = self.cli("apply", *arguments)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(json.loads(result.stdout)["error"]["code"], "input_error")
        self.assertEqual(self.calls(), [])

    def test_offline_requires_every_selected_observation_and_is_deterministic(self):
        fixture = self.directory / "snapshot.json"
        fixture.write_text(json.dumps({"schema_version": 1, "containers": [
            {"name": "alpha", "state": "missing", "container_id": None, "stored_hash": None},
            {"name": "bravo", "state": "stopped", "container_id": "fixture-id", "stored_hash": None},
        ]}), encoding="utf-8")
        first = self.cli("plan", "bravo", "alpha", "--offline", str(fixture))
        second = self.cli("plan", "alpha", "bravo", "--offline", str(fixture))
        self.assertEqual(first.stdout, second.stdout)
        payload = self.assert_success(first)
        self.assertEqual(payload["source"], "offline")
        self.assertEqual([(row["name"], row["state"]) for row in payload["containers"]],
                         [("alpha", "missing"), ("bravo", "stopped")])
        omitted = self.cli("status", "--offline", str(fixture))
        self.assertEqual(omitted.returncode, 2)
        self.assertNotIn("containers", json.loads(omitted.stdout))
        rejected = self.cli("apply", "alpha", "--offline", str(fixture))
        self.assertEqual(rejected.returncode, 2)
        self.assertEqual(self.cli("status", "alpha", "--offline", "").returncode, 2)
        self.assertEqual(self.cli("apply", "alpha", "--offline", "").returncode, 2)
        self.assertEqual(self.cli("apply", "alpha", "--offline=").returncode, 2)
        self.assertEqual(self.calls(), [])
        plain = subprocess.run([sys.executable, str(CLI), "status", "alpha", "--config", str(self.config),
                                "--offline", str(fixture)], env=self.env, cwd=ROOT, stdin=subprocess.DEVNULL, text=True, capture_output=True)
        self.assertTrue(plain.stdout.startswith("OFFLINE fixture:"))

    def test_backend_errors_never_become_missing_and_preflight_all_selected(self):
        self.mixed_state()
        for failure in ("sudo", "inventory", "inventory_json", "inventory_shape", "inspect", "inspect_json",
                        "inspect_id", "inspect_labels_missing", "inspect_hostconfig_missing", "inspect_hostconfig_invalid"):
            with self.subTest(failure=failure):
                result = self.cli("apply", "alpha", "bravo", failure=failure)
                self.assertEqual(result.returncode, 1, result.stderr)
                payload = json.loads(result.stdout)
                self.assertEqual(payload["error"]["code"], "observation_error")
                self.assertNotIn("containers", payload)
                self.assertEqual(self.mutations(), [])
                self.assertTrue(result.stderr.strip())
        self.assertIn("noninteractive sudo", self.cli("status", failure="sudo").stderr)

    def test_partial_provisioning_failure_reports_created_container_and_retry_preserves(self):
        result = self.cli("apply", "alpha", "bravo", failure="provision")
        self.assertEqual(result.returncode, 1)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["error"]["code"], "mutation_error")
        self.assertEqual(payload["completed"], [])
        self.assertEqual(payload["partial"]["name"], "alpha")
        self.assertEqual(payload["partial"]["creation"], "created")
        self.assertEqual(payload["partial"]["created_id"], "created-alpha")
        self.assertEqual(len(payload["partial"]["completed_commands"]), 1)
        self.assertEqual(payload["partial"]["failed_command"]["argv"][4], "exec")
        self.assertNotIn("bravo", self.state()["containers"])
        self.assertNotIn("alice", self.state()["users"])
        count = len(self.mutations())
        retry = self.assert_success(self.cli("apply", "alpha"))
        self.assertEqual(retry["containers"][0]["outcome"], "preserved")
        self.assertEqual(len(self.mutations()), count)

    def test_failed_run_may_leave_a_container_and_retry_preserves_it(self):
        result = self.cli("apply", "alpha", failure="run_after_create")
        self.assertEqual(result.returncode, 1)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["partial"]["creation"], "unknown")
        self.assertIsNone(payload["partial"]["created_id"])
        self.assertEqual(payload["partial"]["completed_commands"], [])
        self.assertIn("inspect", result.stderr.lower())
        self.assertFalse(self.state()["containers"]["alpha"]["running"])
        count = len(self.mutations())
        retry = self.assert_success(self.cli("apply", "alpha"))
        self.assertEqual(retry["containers"][0]["outcome"], "preserved")
        self.assertEqual(retry["containers"][0]["state"], "stopped")
        self.assertEqual(len(self.mutations()), count)

        self.write_state({"containers": {}, "groups": {}, "users": {}})
        env = dict(self.env, FAKE_FAIL="run_after_create")
        text_result = subprocess.run([sys.executable, str(CLI), "apply", "alpha", "--config", str(self.config)],
                                     cwd=ROOT, env=env, stdin=subprocess.DEVNULL, text=True, capture_output=True)
        self.assertEqual(text_result.returncode, 1)
        self.assertIn("status unknown", text_result.stdout)
        self.assertNotIn("Partially created", text_result.stdout)

    def test_bad_creation_output_reports_that_creation_completed(self):
        result = self.cli("apply", "alpha", failure="run_bad_id")
        self.assertEqual(result.returncode, 1)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["partial"]["creation"], "created")
        self.assertIsNone(payload["partial"]["created_id"])
        self.assertEqual(len(payload["partial"]["completed_commands"]), 1)
        self.assertNotIn("alice", self.state()["users"])

    def test_partial_report_includes_prior_results(self):
        self.mixed_state()
        state = self.state()
        del state["containers"]["delta"]
        self.write_state(state)
        result = self.cli("apply", "bravo", "delta", failure="provision")
        self.assertEqual(result.returncode, 1)
        payload = json.loads(result.stdout)
        self.assertEqual([(row["name"], row["outcome"]) for row in payload["completed"]],
                         [("bravo", "preserved")])
        self.assertEqual(payload["partial"]["name"], "delta")

    def test_invalid_config_and_offline_rows_are_rejected(self):
        for value in ("not a mapping", "{}", '{"containers": [null]}',
                      '{"containers": [{"name": "-bad", "ip": "192.168.4.1"}]}',
                      '{"containers": [{"name": "ok", "ip": "not-ip"}]}',
                      '{"containers": [{"name": "a", "ip": "192.168.4.1"}, {"name": "a", "ip": "192.168.4.2"}]}',
                      '{"containers": [{"name": "a", "ip": "192.168.4.1"}, {"name": "b", "ip": "192.168.4.1"}]}',
                      '{"containers": [{"name": "a", "ip": "192.168.4.1", "user": "bad;id"}]}',
                      '{"containers": [{"name": "a", "ip": "192.168.4.1", "image": "bad\\u0000image"}]}'):
            with self.subTest(value=value):
                self.config.write_text(value, encoding="utf-8")
                result = self.cli("status")
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertNotIn("containers", json.loads(result.stdout))
        self.write_config(self.entries)
        fixture = self.directory / "bad.json"
        for row in ({"name": "alpha", "state": "missing"},
                    {"name": "alpha", "state": "unknown", "container_id": None, "stored_hash": None},
                    {"name": "alpha", "state": "missing", "container_id": "wrong", "stored_hash": None}):
            fixture.write_text(json.dumps({"schema_version": 1, "containers": [row]}), encoding="utf-8")
            self.assertEqual(self.cli("plan", "alpha", "--offline", str(fixture)).returncode, 2)
        self.assertEqual(self.calls(), [])

    def test_hash_uses_complete_raw_entry_before_defaults(self):
        entry = {"name": "alpha", "ip": "192.168.4.101", "custom": "kept in hash"}
        self.write_config([entry])
        fixture = self.directory / "one.json"
        fixture.write_text(json.dumps({"schema_version": 1, "containers": [
            {"name": "alpha", "state": "missing", "container_id": None, "stored_hash": None}]}), encoding="utf-8")
        first = self.assert_success(self.cli("plan", "--offline", str(fixture)))["containers"][0]
        self.assertEqual(first["desired_hash"], hashlib.sha256(json.dumps(entry, sort_keys=True, separators=(",", ":")).encode()).hexdigest())
        entry["image"] = "localhost/local/r8-systemd:250708-ubi-init"
        self.write_config([entry])
        second = self.assert_success(self.cli("plan", "--offline", str(fixture)))["containers"][0]
        self.assertNotEqual(first["desired_hash"], second["desired_hash"])
        self.assertEqual(first["commands"][0]["argv"][-1], second["commands"][0]["argv"][-1])

    def test_disabled_entries_remain_visible_but_bulk_operations_skip_them(self):
        self.entries[1]["enabled"] = False
        self.entries[2]["enabled"] = True
        self.entries[3]["enabled"] = False
        self.write_config(self.entries)
        existing = {"id": "disabled-bravo", "running": True, "hash": "old"}
        self.write_state({"containers": {"bravo": existing}, "groups": {}, "users": {}})

        status = self.assert_success(self.cli("status"))["containers"]
        self.assertEqual([(row["name"], row["enabled"]) for row in status],
                         [("alpha", True), ("bravo", False), ("charlie", True), ("delta", False)])
        self.assertEqual(status[1]["state"], "running")
        planned = self.assert_success(self.cli("plan", "--all"))["containers"]
        self.assertEqual([row["name"] for row in planned], ["alpha", "charlie"])
        self.assertEqual(self.mutations(), [])

        applied = self.assert_success(self.cli("apply", "--all"))["containers"]
        self.assertEqual([(row["name"], row["outcome"]) for row in applied],
                         [("alpha", "created"), ("charlie", "created")])
        self.assertEqual(self.state()["containers"]["bravo"], existing)
        self.assertNotIn("delta", self.state()["containers"])
        self.assertNotIn("bob", self.state()["users"])
        self.assertNotIn("dave", self.state()["users"])
        plain = subprocess.run([sys.executable, str(CLI), "status", "bravo", "--config", str(self.config)],
                               cwd=ROOT, env=self.env, stdin=subprocess.DEVNULL, text=True, capture_output=True)
        self.assertEqual(plain.returncode, 0, plain.stderr)
        self.assertIn("disabled", plain.stdout)

    def test_explicit_disabled_names_fail_before_podman(self):
        self.entries[1]["enabled"] = False
        self.write_config(self.entries)
        for operation in ("plan", "apply"):
            for names in (("bravo",), ("alpha", "bravo")):
                with self.subTest(operation=operation, names=names):
                    result = self.cli(operation, *names)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    error = json.loads(result.stdout)["error"]
                    self.assertEqual(error["code"], "input_error")
                    self.assertIn("bravo", error["message"])
        self.assertEqual(self.calls(), [])

    def test_disabled_only_bulk_operations_do_not_need_podman(self):
        self.write_config([dict(entry, enabled=False) for entry in self.entries])
        for operation in ("plan", "apply"):
            payload = self.assert_success(self.cli(operation, "--all", failure="sudo"))
            self.assertEqual(payload["containers"], [])
        self.assertEqual(self.calls(), [])

    def test_enabled_requires_a_boolean_and_disabled_entries_are_validated(self):
        for value in (None, 0, 1, "false", "true", [], {}):
            with self.subTest(enabled=value):
                self.write_config([dict(self.entries[0], enabled=value)])
                result = self.cli("apply", "--all")
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("enabled", json.loads(result.stdout)["error"]["message"])
        self.write_config([dict(self.entries[0], enable=False)])
        self.assertEqual(self.cli("apply", "--all").returncode, 2)
        self.write_config([dict(self.entries[0], enabled=False, ip="invalid")])
        self.assertEqual(self.cli("apply", "--all").returncode, 2)
        self.write_config([self.entries[0], dict(self.entries[1], enabled=False, ip=self.entries[0]["ip"])])
        self.assertEqual(self.cli("apply", "--all").returncode, 2)
        self.assertEqual(self.calls(), [])

    def test_just_recipes_forward_exact_arguments_and_apply_alias(self):
        injection_target = self.directory / "must not exist"
        injection = "$(touch '" + str(injection_target) + "')"
        result = self.recipe("plan", injection)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertFalse(injection_target.exists())
        self.assertEqual(self.calls(), [])
        self.assert_success(self.recipe("plan", "alpha"))
        self.assertEqual(self.mutations(), [])
        self.assert_success(self.recipe("run-containers", "alpha"))
        self.assertEqual([call["args"][0] for call in self.mutations()], ["run", "exec"])
        self.assertNotIn("bravo", self.state()["containers"])
        self.assertEqual(self.recipe("apply").returncode, 2)
        self.assertEqual(self.assert_success(self.recipe("status", "alpha"))["containers"][0]["state"], "running")
        self.assertEqual(self.assert_success(self.recipe("apply", "bravo"))["containers"][0]["outcome"], "created")

    def test_default_commands_list_help_without_observation(self):
        direct = subprocess.run([sys.executable, str(CLI)], cwd=ROOT, env=self.env, stdin=subprocess.DEVNULL, text=True, capture_output=True)
        recipes = subprocess.run(["just"], cwd=ROOT, env=self.env, stdin=subprocess.DEVNULL, text=True, capture_output=True)
        self.assertEqual(direct.returncode, 0, direct.stderr)
        self.assertIn("{status,plan,apply,update-limits}", direct.stdout)
        self.assertEqual(recipes.returncode, 0, recipes.stderr)
        self.assertIn("status *args", recipes.stdout)
        self.assertIn("update-limits *args", recipes.stdout)
        self.assertEqual(self.calls(), [])

    def test_limit_overrides_and_zero_swap_default_without_memory_high(self):
        entries = [
            {"name": "alpha", "ip": "192.168.4.101", "user": "alice", "memory": "32G"},
            {"name": "bravo", "ip": "192.168.4.102", "user": "bob",
             "memory": 17179869184, "memory_swap": "20g", "pids_limit": 2048, "cpus": 12.5},
        ]
        self.write_config(entries)
        planned = self.assert_success(self.cli("plan"))["containers"]
        alpha_run = planned[0]["commands"][0]["argv"]
        self.assertEqual(planned[0]["desired_limits"], {
            "memory": "32g", "memory_bytes": 32 * 1024 ** 3,
            "memory_swap": "32g", "memory_swap_bytes": 32 * 1024 ** 3,
            "pids_limit": 4096, "cpus": 40.0,
        })
        self.assertIn("--memory", alpha_run)
        self.assertEqual(alpha_run[alpha_run.index("--memory") + 1], "32g")
        self.assertEqual(alpha_run[alpha_run.index("--memory-swap") + 1], "32g")
        self.assertNotIn("memory.high", " ".join(alpha_run))

        bravo_run = planned[1]["commands"][0]["argv"]
        self.assertEqual(bravo_run[bravo_run.index("--memory") + 1], "17179869184")
        self.assertEqual(bravo_run[bravo_run.index("--memory-swap") + 1], "20g")
        self.assertEqual(bravo_run[bravo_run.index("--pids-limit") + 1], "2048")
        self.assertEqual(bravo_run[bravo_run.index("--cpus") + 1], "12.5")

    def test_invalid_and_forbidden_limit_specs_are_rejected(self):
        invalid_entries = [
            {"name": "alpha", "ip": "192.168.4.101", "memory_high": "48g"},
            {"name": "alpha", "ip": "192.168.4.101", "memory-high": "48g"},
            {"name": "alpha", "ip": "192.168.4.101", "memory_reservation": "48g"},
            {"name": "alpha", "ip": "192.168.4.101", "memory": "0g"},
            {"name": "alpha", "ip": "192.168.4.101", "memory": -1},
            {"name": "alpha", "ip": "192.168.4.101", "memory": True},
            {"name": "alpha", "ip": "192.168.4.101", "memory": "64tb"},
            {"name": "alpha", "ip": "192.168.4.101", "memory": "64g", "memory_swap": "32g"},
            {"name": "alpha", "ip": "192.168.4.101", "pids_limit": 0},
            {"name": "alpha", "ip": "192.168.4.101", "pids_limit": -1},
            {"name": "alpha", "ip": "192.168.4.101", "pids_limit": True},
            {"name": "alpha", "ip": "192.168.4.101", "cpus": 0},
            {"name": "alpha", "ip": "192.168.4.101", "cpus": "40"},
            {"name": "alpha", "ip": "192.168.4.101", "cpus": True},
        ]
        for entry in invalid_entries:
            with self.subTest(entry=entry):
                self.write_config([entry])
                result = self.cli("status")
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(json.loads(result.stdout)["error"]["code"], "input_error")
        self.assertEqual(self.calls(), [])

    def test_update_limits_dry_run_and_cpu_quota_observation(self):
        gib = 1024 ** 3
        self.write_state({"containers": {
            "bravo": {
                "id": "stable-bravo", "running": True, "hash": None,
                "limits": {"memory_bytes": 64 * gib, "memory_swap_bytes": 64 * gib,
                           "pids_limit": 4096, "cpu_period": 100000, "cpu_quota": 4000000},
            },
            "charlie": {
                "id": "stable-charlie", "running": False, "hash": None,
                "limits": {"memory_bytes": 0, "memory_swap_bytes": 0, "pids_limit": 2048, "nano_cpus": 0},
            },
            "delta": {
                "id": "stable-delta", "running": True, "hash": None,
                "limits": {"memory_bytes": 64 * gib, "memory_swap_bytes": 68 * gib, "pids_limit": 8192, "nano_cpus": 0},
            },
        }, "groups": {}, "users": {}})

        dry_run = self.assert_success(self.cli("update-limits"))
        self.assertEqual((dry_run["operation"], dry_run["mode"]), ("update-limits", "dry-run"))
        by_name = {row["name"]: row for row in dry_run["containers"]}
        self.assertEqual((by_name["alpha"]["action"], by_name["alpha"]["reason"]), ("skip", "missing"))
        self.assertEqual((by_name["bravo"]["limits"], by_name["bravo"]["action"]), ("match", "keep"))
        self.assertEqual(by_name["bravo"]["observed_limits"]["cpus"], 40.0)
        self.assertEqual((by_name["charlie"]["limits"], by_name["charlie"]["action"], by_name["charlie"]["reason"]),
                         ("drift", "skip", "stopped"))
        self.assertEqual(by_name["delta"]["drifted_fields"], ["memory_swap", "pids_limit", "cpus"])
        self.assertEqual(by_name["delta"]["action"], "update")
        self.assertEqual(by_name["delta"]["commands"][0]["argv"][4:], [
            "update", "--memory", "64g", "--memory-swap", "64g", "--pids-limit", "4096", "--cpus", "40", "delta",
        ])
        self.assertEqual(self.mutations(), [])

        plain = subprocess.run([sys.executable, str(CLI), "update-limits", "--config", str(self.config)],
                               cwd=ROOT, env=self.env, stdin=subprocess.DEVNULL, text=True, capture_output=True)
        self.assertEqual(plain.returncode, 0, plain.stderr)
        self.assertIn("sudo -n -- podman update --memory 64g --memory-swap 64g --pids-limit 4096 --cpus 40 delta", plain.stdout)
        self.assertIn("Dry-run summary: 1 to update, 1 compliant, 2 skipped (0 container restarts).", plain.stdout)

    def test_update_limits_apply_guardrails_live_reconcile_and_partial_failure(self):
        gib = 1024 ** 3
        self.write_state({"containers": {
            "bravo": {
                "id": "stable-bravo", "running": True, "hash": "keep-hash",
                "limits": {"memory_bytes": 64 * gib, "memory_swap_bytes": 64 * gib, "pids_limit": 4096, "nano_cpus": 40_000_000_000},
            },
            "charlie": {
                "id": "stable-charlie", "running": True, "hash": "charlie-hash",
                "limits": {"memory_bytes": 0, "memory_swap_bytes": 0, "pids_limit": 2048, "nano_cpus": 0},
            },
            "delta": {
                "id": "stable-delta", "running": True, "hash": "delta-hash",
                "limits": {"memory_bytes": 64 * gib, "memory_swap_bytes": 68 * gib, "pids_limit": 8192, "nano_cpus": 0},
            },
        }, "groups": {}, "users": {}})

        # Guardrails
        for bad_args in (
            ("plan", "--apply"),
            ("status", "--apply"),
            ("apply", "--apply", "alpha"),
            ("update-limits", "--apply"),
            ("update-limits", "--apply", "--offline", "missing.json", "--all"),
        ):
            with self.subTest(bad_args=bad_args):
                res = self.cli(*bad_args)
                self.assertEqual(res.returncode, 2, res.stderr)
                self.assertEqual(json.loads(res.stdout)["error"]["code"], "input_error")
        self.assertEqual(self.mutations(), [])

        # Partial failure on second update (delta) after charlie succeeded
        failed = self.cli("update-limits", "--apply", "--all", failure="update_delta")
        self.assertEqual(failed.returncode, 1)
        payload = json.loads(failed.stdout)
        self.assertEqual(payload["error"]["code"], "mutation_error")
        self.assertEqual([(r["name"], r["outcome"]) for r in payload["completed"]],
                         [("alpha", "skipped"), ("bravo", "kept"), ("charlie", "updated")])
        self.assertEqual(payload["partial"]["name"], "delta")
        self.assertEqual(self.state()["containers"]["charlie"]["id"], "stable-charlie")
        self.assertEqual(self.state()["containers"]["charlie"]["hash"], "charlie-hash")

        # Re-run --apply via just recipe: charlie is now kept, delta is updated
        applied = self.assert_success(self.recipe("update-limits", "--apply", "--all"))
        self.assertEqual([(r["name"], r["outcome"]) for r in applied["containers"]],
                         [("alpha", "skipped"), ("bravo", "kept"), ("charlie", "kept"), ("delta", "updated")])
        self.assertEqual(self.state()["containers"]["delta"]["id"], "stable-delta")
        self.assertEqual(self.state()["containers"]["delta"]["hash"], "delta-hash")

        # Subsequent dry-run shows zero pending updates
        after = self.assert_success(self.cli("update-limits"))
        self.assertEqual([(r["name"], r["action"]) for r in after["containers"]],
                         [("alpha", "skip"), ("bravo", "keep"), ("charlie", "keep"), ("delta", "keep")])

    def test_checked_in_fixture_matches_real_containers_yaml(self):
        real_config = ROOT / "containers.yaml"
        fixture = ROOT / "tests" / "fixtures" / "inventory.json"
        plan_proc = subprocess.run(
            ["just", "plan", "hornetmj1", "hornetmj2", "hornetmj3", "--config", str(real_config), "--offline", str(fixture), "--json"],
            cwd=ROOT, env=self.env, stdin=subprocess.DEVNULL, text=True, capture_output=True,
        )
        plan_data = self.assert_success(plan_proc)
        self.assertEqual([row["action"] for row in plan_data["containers"]], ["create", "preserve", "preserve"])

        limits_proc = subprocess.run(
            ["just", "update-limits", "hornetmj1", "hornetmj2", "hornetmj3", "hornetmj4", "vimkim1", "yeunjun1",
             "--config", str(real_config), "--offline", str(fixture), "--json"],
            cwd=ROOT, env=self.env, stdin=subprocess.DEVNULL, text=True, capture_output=True,
        )
        limits_data = self.assert_success(limits_proc)
        by_name = {row["name"]: row for row in limits_data["containers"]}
        self.assertEqual((by_name["hornetmj1"]["action"], by_name["hornetmj1"]["reason"]), ("skip", "missing"))
        self.assertEqual(by_name["hornetmj2"]["action"], "update")
        self.assertEqual((by_name["hornetmj3"]["action"], by_name["hornetmj3"]["reason"]), ("skip", "stopped"))
        self.assertEqual((by_name["hornetmj4"]["limits"], by_name["hornetmj4"]["action"]), ("match", "keep"))
        self.assertEqual(by_name["vimkim1"]["drifted_fields"], ["memory", "memory_swap", "pids_limit", "cpus"])
        self.assertEqual(by_name["yeunjun1"]["drifted_fields"], ["memory_swap", "pids_limit", "cpus"])
        self.assertEqual(self.calls(), [])


if __name__ == "__main__":
    unittest.main()

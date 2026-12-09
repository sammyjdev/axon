"""Fase 4, S6 (crit 26, 27, 30, 31): the server kit, read as files. The kit itself runs
for real in the CI job `vps-kit` (deploy/vps/ci/vps-kit.sh)."""

from __future__ import annotations

import configparser
import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
KIT = ROOT / "deploy" / "vps"
SCRIPTS = ["postgres-config.sh", "users-roles.sh", "install-axon.sh", "rehearse-migration.sh",
           "restore-proof.sh", "axon-watch.sh", "rollback.sh"]
UNITS = ["axon-mcp.service", "axon-dump.service", "axon-dump.timer", "axon-watch.service",
         "axon-watch.timer"]


def _unit(name: str) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(strict=False, interpolation=None,
                                       comment_prefixes=("#", ";"))
    parser.optionxform = str  # systemd keys are case sensitive
    parser.read(KIT / "units" / name, encoding="utf-8")
    return parser


def test_the_kit_ships_every_file():
    for name in [*SCRIPTS, "axonctl", "lib.sh", "sql/roles.sql", "requirements.lock",
                 "triagem-termos.txt", "etc/axon.env", "etc/axon.toml", "etc/identity.toml",
                 "units/postgresql@16-main.service.d/50-axon-memory.conf",
                 *(f"units/{u}" for u in UNITS)]:
        assert (KIT / name).is_file(), name
    for name in [*SCRIPTS, "axonctl", "ci/vps-kit.sh"]:
        assert os.access(KIT / name, os.X_OK), name


def test_the_lock_pins_every_requirement_with_hashes():
    text = (KIT / "requirements.lock").read_text(encoding="utf-8")
    pins = re.findall(r"^([a-z0-9][a-z0-9._-]*)==\S+ \\$", text, flags=re.M | re.I)
    assert {"mcp", "asyncpg", "typer", "uvicorn", "hatchling"} <= {p.lower() for p in pins}
    blocks = re.split(r"^(?=[a-z0-9][a-z0-9._-]*==)", text, flags=re.M | re.I)
    assert all("--hash=sha256:" in b for b in blocks if "==" in b)


def test_axon_mcp_service_values():
    unit = _unit("axon-mcp.service")
    u, s = unit["Unit"], unit["Service"]
    assert u["Wants"] == u["After"] == "postgresql@16-main.service"
    assert u["StartLimitIntervalSec"] == "0"
    assert (s["User"], s["UMask"]) == ("axon", "0027")
    assert s["ExecStart"] == ("/opt/axon/venv/bin/axon serve --transport http --host 127.0.0.1"
                              " --port 8766 --tools memory")
    assert (s["Restart"], s["RestartSec"]) == ("always", "5s")
    assert (s["MemoryHigh"], s["MemoryMax"]) == ("192M", "256M")
    for key, want in {"NoNewPrivileges": "yes", "ProtectSystem": "strict",
                      "ProtectHome": "yes", "PrivateTmp": "yes",
                      "ReadWritePaths": "/var/lib/axon", "IPAddressDeny": "any",
                      "IPAddressAllow": "localhost",
                      "Environment": "AXON_MCP_TOKEN_FILE=%d/axon-mcp-token",
                      "LoadCredentialEncrypted": "axon-mcp-token"}.items():
        assert s[key] == want, key


def test_the_env_file_holds_no_secret_and_the_socket_dsn():
    lines = dict(
        line.split("=", 1) for line in (KIT / "etc" / "axon.env").read_text().splitlines()
        if line and not line.startswith("#"))
    assert lines == {
        "AXON_PARTITION": "personal", "AXON_AGENT": "nora", "AXON_MIGRATE_ON_OPEN": "0",
        "AXON_STATEMENT_TIMEOUT_MS": "10000", "AXON_TOOL_TIMEOUT_S": "20",
        "AXON_CONFIG": "/etc/axon/axon.toml", "AXON_ENGINE": "/var/lib/axon",
        "AXON_PG_URL": "postgresql://axon_app@/axon?host=/var/run/postgresql",
    }
    assert ":" not in lines["AXON_PG_URL"].split("//", 1)[1].split("@", 1)[0]


def test_the_postgres_drop_in_and_the_timers():
    dropin = configparser.ConfigParser()
    dropin.optionxform = str
    dropin.read(KIT / "units" / "postgresql@16-main.service.d" / "50-axon-memory.conf")
    assert (dropin["Service"]["MemoryHigh"], dropin["Service"]["MemoryMax"]) == ("384M", "512M")
    dump = _unit("axon-dump.timer")["Timer"]
    assert (dump["OnCalendar"], dump["Persistent"]) == ("*-*-* 23:30:00 UTC", "true")
    service = _unit("axon-dump.service")["Service"]
    assert service["User"] == "axon"
    assert service["ExecStart"] == "/opt/axon/venv/bin/axon db dump --out /var/backups/axon"
    watch = _unit("axon-watch.timer")["Timer"]
    assert (watch["OnCalendar"], watch["Persistent"]) == ("*:0/10", "true")
    assert _unit("axon-watch.service")["Service"]["User"] == "axon"


def test_postgres_config_and_roles_hold_the_landing_values():
    config = (KIT / "postgres-config.sh").read_text(encoding="utf-8")
    for value in ("listen_addresses = ''", "shared_buffers = 128MB", "max_connections = 20",
                  "work_mem = 4MB",
                  "local   axon,axon_rehearsal,axon_restore_test   axon_app,axon_migrate"
                  "   peer map=axon"):
        assert value in config, value
    assert re.search(r"\baxon\s+axon\s+axon_app$", config, flags=re.M)
    assert re.search(r"^axon\s+axon-migrate\s+axon_migrate\"?$", config, flags=re.M)
    roles = (KIT / "sql" / "roles.sql").read_text(encoding="utf-8")
    assert "CREATE ROLE axon_owner NOLOGIN" in roles
    assert "CREATE ROLE axon_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS" in roles
    assert "GRANT axon_owner TO axon_migrate WITH INHERIT FALSE, SET TRUE" in roles
    assert "ALTER ROLE axon_app SET statement_timeout = '10s'" in roles


def test_install_axon_makes_the_folders_and_files_of_the_plan():
    text = (KIT / "install-axon.sh").read_text(encoding="utf-8")
    for line in ("ensure_dir /var/lib/axon 0751 axon:axon",
                 "ensure_dir /var/lib/axon/data 0751 axon:axon",
                 "ensure_dir /var/lib/axon/data/trace 2750 axon:openbot",
                 "ensure_dir /var/lib/axon/reports 2750 axon:openbot",
                 "ensure_dir /var/lib/axon/import 0700 axon:axon",
                 "ensure_dir /var/backups/axon 0750 axon:axon",
                 '"$OPT/bin/axonctl" 0755 root:root',
                 "--require-hashes"):
        assert line in text, line
    prepare = text.split("prepare() {", 1)[1].split("\n}\n", 1)[0]
    assert "systemctl enable" not in prepare and "db migrate" not in prepare
    activate = text.split("activate() {", 1)[1].split("\n}\n", 1)[0]
    assert "systemd-creds" not in activate and "openssl" not in activate
    identity = (KIT / "etc" / "identity.toml").read_text(encoding="utf-8")
    assert 'restricted_root = "none"' in identity and "work_projects = []" in identity
    toml = (KIT / "etc" / "axon.toml").read_text(encoding="utf-8")
    assert "abstention = false" in toml and "validity_labels = __VALIDITY_LABELS__" in toml
    assert 'if [ "$LABELS" = on ]; then toml=true; else toml=false; fi' in text


def test_rollback_touches_only_the_three_units():
    text = (KIT / "rollback.sh").read_text(encoding="utf-8")
    assert 'UNITS="axon-mcp.service axon-dump.timer axon-watch.timer"' in text
    body = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    for forbidden in ("dropdb", "DROP", "rm ", "userdel", "deluser", "apt", "systemd-creds",
                      "credstore", "postgresql", "DROP ROLE"):
        assert forbidden not in body, forbidden


def test_axonctl_picks_the_role_by_os_user_and_keeps_the_callers_agent():
    text = (KIT / "axonctl").read_text(encoding="utf-8")
    assert "axon) role=axon_app ;;" in text and "axon-migrate) role=axon_migrate ;;" in text
    assert "export AXON_OWNER_ROLE=axon_owner AXON_APP_ROLE=axon_app" in text
    assert 'export AXON_AGENT="$caller_agent"' in text


_SECRET = re.compile(
    r"password\s*=\s*['\"]?[^\s'\"<>$`{]|PGPASSWORD\s*=\s*['\"]?[^\s'\"<>$`{]"
    r"|Bearer\s+[A-Za-z0-9._~+/=-]{12,}", re.I)


def test_no_password_or_token_value_in_deploy_or_docs():
    found = []
    for folder in (ROOT / "deploy", ROOT / "docs"):
        for path in folder.rglob("*"):
            if not path.is_file() or path.suffix in {".png", ".jpg", ".pdf"}:
                continue
            if path.name == "requirements.lock":
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            # the throwaway password of the test container, in old plans of the suite
            text = text.replace('password="axon"', "")
            found += [f"{path.relative_to(ROOT)}: {m.group(0)[:30]}"
                      for m in _SECRET.finditer(text)]
    assert found == []


@pytest.mark.skipif(os.geteuid() == 0, reason="checks the non-root refusal")
@pytest.mark.parametrize("script", [s for s in SCRIPTS if s != "axon-watch.sh"])
def test_every_script_exits_2_when_not_root(script, tmp_path):
    args = {"install-axon.sh": ["--stage", "prepare"], "rehearse-migration.sh": ["--lock", "x"],
            "restore-proof.sh": ["--lock", "x"]}.get(script, [])
    done = subprocess.run(["bash", str(KIT / script), *args, "--check"],  # noqa: S603, S607
                          capture_output=True, text=True, check=False, cwd=tmp_path)
    assert done.returncode == 2, (script, done.stderr)
    assert done.stdout == ""


@pytest.mark.skipif(os.geteuid() == 0, reason="checks the non-root refusal")
def test_the_watch_runs_only_as_root_or_axon(tmp_path):
    done = subprocess.run(["bash", str(KIT / "axon-watch.sh"), "--check"],  # noqa: S603, S607
                          capture_output=True, text=True, check=False, cwd=tmp_path)
    assert done.returncode == 2


def test_the_ci_runs_shellcheck_and_the_vps_kit():
    import yaml

    jobs = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text())["jobs"]
    assert "shellcheck" in jobs["shellcheck"]["steps"][-1]["run"]
    assert jobs["vps-kit"]["runs-on"] == "ubuntu-24.04"
    assert "deploy/vps/ci/vps-kit.sh" in jobs["vps-kit"]["steps"][-1]["run"]
    kit = (KIT / "ci" / "vps-kit.sh").read_text(encoding="utf-8")
    steps = ["G-1 postgres-config.sh", "G-2 users-roles.sh", "G-2b install-axon.sh",
             "systemd-analyze verify", "G-3 rehearse-migration.sh", "G-4 credential and activate",
             "MCP initialize", "restart Postgres, then axon-mcp", "axon_remember and axon_forget",
             "axon-dump.service and borgmatic", "G-8 restore-proof.sh", "axon-watch.service",
             "export openbot-memories", "rollback.sh, then a second run"]
    at = [kit.index(f'step "{name}') for name in steps]
    for word in ("REHEARSAL PASS 10/10", "systemd-creds encrypt", "not 401", "axon_health",
                 "RESTORE PROOF PASS", "expect_out unchanged"):
        assert word in kit, word
    assert at == sorted(at)


def test_deploy_doc_lists_every_g_ops_step_rollback_way_backs_and_rotation():
    text = (ROOT / "docs" / "DEPLOY-VPS.md").read_text(encoding="utf-8")
    for step in ["G-0", "G-1", "G-2", "G-2b", "G-3", "G-4", "G-5", "G-6", "G-7", "G-8", "G-9",
                 "G-10", "G-11", "G-12", "G-13"]:
        assert f"| {step} " in text, step
    for command in ("rollback.sh", "db way-back 0014", "db way-back 0013 --read-only",
                    "db way-back 0013 --full", "## Token rotation",
                    "sudo rm /etc/credstore.encrypted/axon-mcp-token",
                    "systemd-creds encrypt --name=axon-mcp-token",
                    "sudo systemctl restart axon-mcp", "Authorization"):
        assert command in text, command


def test_reliability_states_the_pilot_limits():
    text = (ROOT / "docs" / "RELIABILITY.md").read_text(encoding="utf-8")
    section = text.split("## Phase 4: the self-hosted pilot", 1)[1].split("\n## ", 1)[0]
    for phrase in ("one agent, partition `personal`", "declared origin", "share one OS user",
                   "written exception", "no model on the capture path", "(7 days)",
                   "7 daily / 4 weekly / 6 monthly"):
        assert phrase in section, phrase


def test_no_document_says_axon_may_hold_client_or_employer_data():
    pattern = re.compile(r"(may|can|will) (hold|store|keep) (client|employer)", re.I)
    hits = [p.name for p in (ROOT / "docs").rglob("*.md") if pattern.search(p.read_text())]
    assert hits == []


def test_no_step_turns_the_validity_labels_on():
    """Q-M3: criterion 11 failed, so the flag stays off in the kit, the G-ops and CI."""
    install = (KIT / "install-axon.sh").read_text(encoding="utf-8")
    assert "\nLABELS=off\n" in install
    for path in (ROOT / "docs" / "DEPLOY-VPS.md", KIT / "ci" / "vps-kit.sh",
                 ROOT / ".github" / "workflows" / "ci.yml"):
        text = path.read_text(encoding="utf-8")
        assert "--validity-labels on" not in text, path
        assert "validity_labels = true" not in text, path

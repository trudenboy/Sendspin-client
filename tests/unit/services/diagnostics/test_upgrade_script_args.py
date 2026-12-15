"""upgrade.sh must install the version it was asked for.

Seen on the LXC test container: ``upgrade.sh --branch v2.76.0`` installed
2.77.0-rc.1. The script parses its arguments (shifting them away) and only
then updates itself and re-executes with ``"$@"`` — by then empty, so the
fresh copy fell back to ``main``. The in-app update runs exactly this
command, so a 2.75 install asked to update to the stable release received
whatever was on ``main``.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[4]
UPGRADE = REPO / "deployment" / "lxc" / "upgrade.sh"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def _fake_wget(bin_dir: Path, fetched_script: str) -> None:
    """A wget that 'downloads' *fetched_script* for any -O target."""
    wget = bin_dir / "wget"
    wget.write_text(
        "#!/bin/bash\n"
        'out=""\n'
        'while [[ $# -gt 0 ]]; do if [[ "$1" == "-O" ]]; then out="$2"; shift 2; else shift; fi; done\n'
        f"cat > \"$out\" <<'SCRIPT'\n{fetched_script}\nSCRIPT\n"
    )
    wget.chmod(wget.stat().st_mode | stat.S_IEXEC)


def _run(
    tmp_path: Path, args: list[str], env_extra: dict[str, str] | None = None, fetched: str = ""
) -> subprocess.CompletedProcess:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    _fake_wget(bin_dir, fetched)
    script = tmp_path / "upgrade.sh"
    shutil.copy(UPGRADE, script)
    env = {k: v for k, v in os.environ.items() if not k.startswith("_SELF_UPDATED") and not k.startswith("_UPGRADE_")}
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    env.update(env_extra or {})
    return subprocess.run(["bash", str(script), *args], capture_output=True, text=True, env=env, timeout=30)


def test_a_self_update_hands_the_new_script_the_arguments_it_was_given(tmp_path):
    newer = '#!/bin/bash\necho "ARGS=$*"\necho "FORWARDED=${_UPGRADE_ARGS_FORWARDED:-}"\nexit 0'

    result = _run(tmp_path, ["--branch", "v2.76.0"], fetched=newer)

    assert "ARGS=--branch v2.76.0" in result.stdout, result.stdout + result.stderr
    assert "FORWARDED=1" in result.stdout


def test_a_script_handed_off_without_its_arguments_stops_instead_of_installing_main(tmp_path):
    """An older upgrade.sh drops the arguments when it hands off. The fresh
    copy cannot know which version was asked for, and installing main would
    be a guess — it must stop and say to run the update again (the installed
    script is now the fixed one, so the second run keeps its arguments)."""
    result = _run(tmp_path, [], env_extra={"_SELF_UPDATED": "1"})

    assert result.returncode != 0
    assert "run the update again" in (result.stdout + result.stderr).lower()


@pytest.mark.parametrize("install_fails", [False, True])
def test_lxc_runtime_survives_staged_directory_move(tmp_path, install_fails):
    """Ubuntu 24.04 has Python 3.12. The wrapper must use the staged 3.13 even after the swap."""
    stage = tmp_path / "stage"
    stage.mkdir()
    bindir = tmp_path / "bin"
    bindir.mkdir()
    pip = bindir / "pip3"
    pip.write_text(
        """#!/bin/bash
set -eu
[[ " $* " == *" --target "* ]] || exit 42
while [[ "$1" != --target ]]; do shift; done
mkdir -p "$2/bin"
cat >"$2/bin/uv" <<'UV'
#!/bin/bash
set -eu
echo "$@" >> "$LOG"
if [[ "$1" = pip && "$FAIL_INSTALL" = yes ]]; then exit 43; fi
if [[ "$1" = venv ]]; then
    mkdir -p "${!#}/bin"
    printf '#!/bin/sh\necho "$@"\n' > "${!#}/bin/python"
    chmod +x "${!#}/bin/python"
fi
UV
chmod +x "$2/bin/uv"
"""
    )
    pip.chmod(0o755)
    log = tmp_path / "log"
    env = dict(
        os.environ, PATH=f"{bindir}:{os.environ['PATH']}", LOG=str(log), FAIL_INSTALL="yes" if install_fails else "no"
    )
    # Execute the real dependency and registration steps, with no system pip access.
    source = UPGRADE.read_text()
    functions = source[source.index("update_python_dependencies() {") : source.index("backup_systemd_units() {")]
    target = stage / "deployment" / "lxc"
    target.mkdir(parents=True)
    shutil.copy(UPGRADE.with_name("install-runtime.sh"), target)
    (stage / "pyproject.toml").touch()
    harness = (
        'set -eu\ndie() { echo "$*" >&2; exit 1; }\n'
        + functions
        + """
update_python_dependencies "$1/requirements.txt"
mv "$1" "$2"
register_editable_install "$2"
validate_import_tree "$2"
"""
    )
    result = subprocess.run(
        ["bash", "-c", harness, "upgrade", str(stage), str(tmp_path / "app")],
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    if install_fails:
        assert result.returncode == 43
        assert stage.is_dir()
        assert not (tmp_path / "app").exists()
        return
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "-"
    app = tmp_path / "app"
    assert subprocess.check_output([app / "sendspin-client", "--version"], text=True).strip() == (
        "-m sendspin_bridge --version"
    )
    assert "--python 3.13" in log.read_text()
    assert "--relocatable" in log.read_text()
    assert "--no-deps" in log.read_text()
    assert str(stage / "requirements.txt") in log.read_text()


def test_lxc_preflight_imports_current_bridge(tmp_path):
    """Exercise the embedded Python against the current tree after module moves (#615)."""
    source = UPGRADE.read_text()
    check = source[source.index("validate_import_tree() {") : source.index("backup_systemd_units() {")]
    result = subprocess.run(
        ["bash", "-c", check + '\nvalidate_import_tree "$1"', "preflight", str(REPO)],
        env=dict(os.environ, CONFIG_DIR=str(tmp_path)),
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "import-ok" in result.stdout


def test_tagged_lxc_install_downloads_the_release_with_the_web_ui(tmp_path):
    """GitHub source archives lack the compiled SPA included in the release asset."""
    source = UPGRADE.with_name("install.sh").read_text()
    download = source[source.index("download_repo_snapshot() {") : source.index("sync_app_tree() {")]
    wget = tmp_path / "wget"
    wget.write_text(
        '#!/bin/bash\n[[ "$*" == *"/releases/download/v3.3.1-beta.7/sendspin-bt-bridge-3.3.1-beta.7.tar.gz"* ]]'
        ' || exit 1\ntar -czf - -C "$FIXTURE" release\n'
    )
    wget.chmod(0o755)
    (tmp_path / "release").mkdir()
    (tmp_path / "extract").mkdir()
    harness = """set -euo pipefail
REF_KIND=tags
GITHUB_REPO=example/repo
GITHUB_BRANCH=v3.3.1-beta.7
ARCHIVE_URL=source.tar.gz
"""
    result = subprocess.run(
        ["bash", "-c", harness + download + '\ndownload_repo_snapshot "$FIXTURE/extract"'],
        env=dict(os.environ, PATH=f"{tmp_path}:/usr/bin:/bin", FIXTURE=str(tmp_path)),
        text=True,
        capture_output=True,
        timeout=5,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == str(tmp_path / "extract" / "release")

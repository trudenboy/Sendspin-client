"""Compare the bridge's WS command shapes and media pins with a MA server git ref or tag.

Run with Python 3.14 (the MA server's Python version). No server code is executed.
This static release check complements the loopback and live deployment tests.
"""

from __future__ import annotations

import argparse
import ast
import json
import subprocess
from pathlib import Path

COMMANDS = {
    "auth/authorization_url": {"provider_id", "return_url"},
    "auth/token/create": {"name"},
    "players/all": set(),
    "players/cmd/next": {"player_id"},
    "players/cmd/previous": {"player_id"},
    "players/cmd/volume_mute": {"player_id", "muted"},
    "players/cmd/volume_set": {"player_id", "volume_level"},
    "players/cmd/group_volume": {"player_id", "volume_level"},
    "players/cmd/group_volume_mute": {"player_id", "muted"},
    "player_queues/all": set(),
    "player_queues/items": {"queue_id", "limit", "offset"},
    "player_queues/next": {"queue_id"},
    "player_queues/previous": {"queue_id"},
    "player_queues/repeat": {"queue_id", "repeat_mode"},
    "player_queues/seek": {"queue_id", "position"},
    "player_queues/shuffle": {"queue_id", "shuffle_enabled"},
}


def check_commands(source: str, pending: set[str]) -> list[str]:
    errors = []
    for fn in ast.walk(ast.parse(source)):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in fn.decorator_list:
            if not isinstance(dec, ast.Call) or not dec.args or getattr(dec.func, "id", None) != "api_command":
                continue
            name = getattr(dec.args[0], "value", None)
            if name not in pending:
                continue
            pending.remove(name)
            args = fn.args
            params = {a.arg for a in args.args + args.kwonlyargs}
            required = {a.arg for a in args.args[: len(args.args) - len(args.defaults)]} - {"self"}
            required.update(a.arg for a, d in zip(args.kwonlyargs, args.kw_defaults, strict=True) if d is None)
            if not required <= COMMANDS[name] <= params:
                errors.append(f"{name} incompatible with {ast.unparse(args)}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", type=Path)
    parser.add_argument("--tag", default="2.11.0")
    parser.add_argument("--ref", default="", help="Git ref/branch/commit to inspect instead of refs/tags/<tag>.")
    args = parser.parse_args()

    def git(*cmd: str) -> str:
        return subprocess.check_output(["git", "-C", str(args.repository), *cmd], text=True)

    target_label = args.ref or args.tag
    target_spec = f"{args.ref}^{{commit}}" if args.ref else f"refs/tags/{args.tag}^{{commit}}"
    commit = git("rev-parse", "--verify", target_spec).strip()
    print(f"Music Assistant {target_label} ({commit})")
    manifest = json.loads(git("show", f"{commit}:music_assistant/providers/sendspin/manifest.json"))
    pins = (Path(__file__).resolve().parents[1] / "requirements.txt").read_text().splitlines()
    errors = []
    for package in ("aiosendspin", "av"):
        matches = [
            p.replace("[server]", "") for p in manifest["requirements"] if p.split("[")[0].split("==")[0] == package
        ]
        if len(matches) != 1 or matches[0] not in pins:
            errors.append(f"Review {package} pin against MA provider {matches}")
    pending = set(COMMANDS)
    for module in ("webserver/auth", "players/base", "players/playback", "players/volume", "player_queues/controller"):
        errors.extend(check_commands(git("show", f"{commit}:music_assistant/controllers/{module}.py"), pending))
    errors.extend(f"Missing command {name}" for name in sorted(pending))
    for error in errors:
        print(error)
    if not errors:
        print(f"Matched {len(COMMANDS)} command signatures and both media pins.")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())

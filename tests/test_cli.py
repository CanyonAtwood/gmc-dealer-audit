import pytest
from audit.__main__ import build_parser


def test_all_commands_exist():
    sub = next(a for a in build_parser()._actions if a.dest == "command")
    assert set(sub.choices) == {"login", "check-session", "load", "run", "worker", "status", "findings", "verify", "report"}


def test_workers_is_configurable():
    args = build_parser().parse_args(["run", "--workers", "5", "--qa-workers", "1"])
    assert int(args.workers) == 5 and args.qa_workers == 1
    assert build_parser().parse_args(["run", "--workers", "auto"]).workers == "auto"

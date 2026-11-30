"""Smoke tests for the command-line entry points."""

# Copyright 2026 Garmin Ltd. or its subsidiaries.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

from __future__ import annotations

import json
from datetime import date
from io import BytesIO, StringIO
from pathlib import Path
from typing import Any

import pytest

from garmin_personal_api import (
    DEFAULT_BASE_URL,
    BearerToken,
    GarminPersonalApiClient,
    GarminPersonalApiError,
    HttpError,
    __version__,
    api_keys,
    cli,
)
from garmin_personal_api.downloads import save_download

from .helpers import StubSession, make_response

TODAY = date.today().isoformat()


def test_missing_interactive_dependency_shows_install_command(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def missing_rich(name: str) -> None:
        assert name == "rich"
        raise ModuleNotFoundError(name="rich")

    monkeypatch.setattr(cli.importlib, "import_module", missing_rich)

    assert cli.main([]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "pip install 'garmin-connect-personal-api-python[interactive]'" in captured.err


def test_interactive_menu_titles_and_order() -> None:
    from garmin_personal_api.interactive import (
        _INTERACTIVE_MENU_ITEMS,
        _MENU_CATEGORIES,
        _MENU_COMMANDS_BY_NAME,
    )

    expected = [
        ("Activities", "activities"),
        ("Daily Stress", "stress"),
        ("Daily Steps", "steps"),
        ("Daily Hydration", "hydration"),
        ("Effective Weight Goals", "effective-weight-goals"),
        ("Weight Measurements", "weight-measurements"),
        ("Food Logs", "food-logs"),
        ("User Profile Settings", "profile-settings"),
        ("Daily Sleep", "sleep"),
        ("Daily Sleep Summaries", "sleep-summaries"),
        ("Daily Body Battery", "body-battery"),
        ("User Daily Summaries", "daily-summaries"),
        ("Daily Heart Rate", "heart-rate"),
        ("Daily HRV", "hrv"),
        ("Daily HRV Summaries", "hrv-summaries"),
        ("Daily VO2 Max", "vo2-max"),
        ("Heart Rate Zones", "heart-rate-zones"),
        ("Menstrual Cycle Summary", "menstrual-cycle-summary"),
        ("Menstrual Cycle Day View", "menstrual-cycle-day-view"),
        ("Fitness Age", "fitness-age"),
        ("Daily SpO2", "spo2"),
        ("Wellness Activity Summaries", "wellness-activity-summaries"),
        ("Reload Bearer Token", "refresh-token"),
    ]
    assert (
        (1, "Activity Data", "activity-data"),
        (2, "Health Data", "health-data"),
        (3, "Women's Health Data", "womens-health-data"),
        (4, "User Profile Settings", "profile-settings"),
        (5, *expected[-1]),
    ) == _INTERACTIVE_MENU_ITEMS
    expected_groups = (
        ("Activity Data", [1, 22]),
        ("Health Data", [2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 15, 16, 17, 20, 21]),
        ("Women's Health Data", [18, 19]),
    )
    for (title, commands), (expected_title, numbers) in zip(
        _MENU_CATEGORIES.values(), expected_groups, strict=True
    ):
        assert title == expected_title
        assert [(_MENU_COMMANDS_BY_NAME[name].label, name) for name in commands] == [
            expected[number - 1] for number in numbers
        ]
    grouped_commands = [name for _, commands in _MENU_CATEGORIES.values() for name in commands]
    grouped_commands += [
        command for _, _, command in _INTERACTIVE_MENU_ITEMS if command in _MENU_COMMANDS_BY_NAME
    ]
    assert len(grouped_commands) == len(set(grouped_commands)) == len(_MENU_COMMANDS_BY_NAME)
    assert set(grouped_commands) == set(_MENU_COMMANDS_BY_NAME)


def test_interactive_root_shows_categories_and_profile_settings() -> None:
    output = StringIO()
    errors = StringIO()
    answers = iter(["q"])
    session = StubSession()

    assert cli.run_interactive(
        GarminPersonalApiClient("token", session=session),
        input_func=lambda prompt: next(answers),
        output=output,
        error_output=errors,
        color=False,
    ) == 0

    for label in ("Activity Data", "Health Data", "Women's Health Data", "User Profile Settings"):
        assert label in output.getvalue()
    assert "Daily Stress" not in output.getvalue()
    assert "Activity Types" not in output.getvalue()
    assert "User Profile Data" not in output.getvalue()
    assert errors.getvalue() == ""
    assert session.calls == []


@pytest.mark.parametrize(
    ("category", "option", "dates", "path"),
    [
        (
            "1",
            "2",
            [TODAY, TODAY],
            f"/wellnessactivity-service/activity/summary/range/{TODAY}/{TODAY}",
        ),
        ("2", "1", [TODAY, TODAY], f"/usersummary-service/stats/stress/daily/{TODAY}/{TODAY}"),
        ("3", "1", [TODAY], f"/periodichealth-service/menstrualcycle/summary/{TODAY}"),
    ],
)
def test_interactive_category_runs_command_and_stays_in_submenu(
    category: str, option: str, dates: list[str], path: str
) -> None:
    session = StubSession(make_response({"ok": True}))
    output = StringIO()
    errors = StringIO()
    answers = iter([category, option, *dates, "b", "q"])

    assert cli.run_interactive(
        GarminPersonalApiClient("token", session=session),
        input_func=lambda prompt: next(answers),
        output=output,
        error_output=errors,
        color=False,
    ) == 0

    assert len(session.calls) == 1
    assert session.calls[0][1].endswith(path)
    assert '"ok": true' in output.getvalue()
    assert output.getvalue().count("Back to main menu") == 2
    assert output.getvalue().count("Available data sets") == 2
    assert errors.getvalue() == ""


def test_interactive_activity_browser_returns_to_category() -> None:
    session = _activity_stub()
    output = StringIO()
    errors = StringIO()
    answers = iter(["1", "1", "0", "1", "b", "b", "b", "q"])

    assert cli.run_interactive(
        GarminPersonalApiClient("token", session=session),
        input_func=lambda prompt: next(answers),
        output=output,
        error_output=errors,
        color=False,
    ) == 0

    assert len(session.calls) == 2
    assert session.calls[0][1].endswith(_TYPES_PATH)
    assert session.calls[1][1].endswith(_SEARCH_PATH)
    assert "Morning Run" in output.getvalue()
    assert "activity details" in output.getvalue()
    assert output.getvalue().count("Back to main menu") == 2
    assert output.getvalue().count("Available data sets") == 2
    assert errors.getvalue() == ""


def test_interactive_submenu_recovers_from_invalid_input_cancellation_and_api_error() -> None:
    session = StubSession(make_response({"error": "failed"}, status_code=500))
    output = StringIO()
    errors = StringIO()
    answers = iter(["2", "99", "1", "b", "1", "", "", "q"])

    assert cli.run_interactive(
        GarminPersonalApiClient("token", session=session),
        input_func=lambda prompt: next(answers),
        output=output,
        error_output=errors,
        color=False,
    ) == 0

    assert len(session.calls) == 1
    assert errors.getvalue().count("Invalid selection") == 1
    assert "Choose 1 through 17, b, or q." in errors.getvalue()
    assert "HTTP 500" in errors.getvalue()
    assert output.getvalue().count("Back to main menu") == 4
    assert output.getvalue().count("Available data sets") == 1


def test_interactive_numeric_profile_settings_and_reload_remain_at_root() -> None:
    output = StringIO()
    errors = StringIO()
    answers = iter(["4", "5", "q"])
    refreshes: list[bool] = []
    session = StubSession(make_response({"ok": True}))

    assert cli.run_interactive(
        GarminPersonalApiClient("token", session=session),
        input_func=lambda prompt: next(answers),
        output=output,
        error_output=errors,
        color=False,
        refresh_token=lambda: refreshes.append(True),
    ) == 0

    assert refreshes == [True]
    assert len(session.calls) == 1
    assert session.calls[0][1].endswith("/userprofile-service/userprofile/settings")
    assert '"ok": true' in output.getvalue()
    assert "Back to main menu" not in output.getvalue()
    assert errors.getvalue() == ""
    assert output.getvalue().count("Available data sets") == 3


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("hrv", "heart rate variability (HRV) summary and readings"),
        ("hrv-summaries", "daily heart rate variability (HRV) summaries"),
    ],
)
def test_hrv_help_describes_response_granularity(
    command: str, expected: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as raised:
        cli.build_parser().parse_args([command, "--help"])
    assert raised.value.code == 0
    assert expected in " ".join(capsys.readouterr().out.split())


@pytest.mark.parametrize(
    "command",
    [
        "weight-goal",
        "weight",
        "profile",
        "summary",
        "daily-summary",
        "summaries",
        "hrv-range",
        "menstrual-cycle",
        "wellness-activity",
    ],
)
def test_replaced_cli_names_are_rejected(command: str) -> None:
    with pytest.raises(SystemExit) as raised:
        cli.build_parser().parse_args([command])
    assert raised.value.code == 2


@pytest.mark.parametrize("argv", [["--help"], ["activity-download", "--help"]])
def test_download_help_uses_natural_action_description(
    argv: list[str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as raised:
        cli.build_parser().parse_args(argv)
    assert raised.value.code == 0
    help_text = " ".join(capsys.readouterr().out.split())
    assert "Download original activity file." in help_text
    assert "Get download" not in help_text
    if argv[0] == "activity-download":
        assert "Activity ID to download." in help_text


@pytest.fixture
def download_client(monkeypatch: pytest.MonkeyPatch) -> GarminPersonalApiClient:
    response = make_response(None)
    response._content = b"PK\x03\x04binary\xff"
    client = GarminPersonalApiClient("token", session=StubSession(response))
    monkeypatch.setattr(cli, "PersonalApiAuthenticator", _stub_authenticator([]))
    monkeypatch.setattr(cli, "GarminPersonalApiClient", lambda *args, **kwargs: client)
    return client


def test_download_cli_file_options(
    download_client: GarminPersonalApiClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    args = ["--api-key", "personal-key", "activity-download", "123"]
    assert cli.main(args) == 0
    destination = tmp_path / "activity-123.zip"
    assert destination.read_bytes() == b"PK\x03\x04binary\xff"
    destination.write_bytes(b"existing")
    assert cli.main(args) == 1
    assert destination.read_bytes() == b"existing"
    assert cli.main([*args, "--force"]) == 0
    assert destination.read_bytes() == b"PK\x03\x04binary\xff"
    assert cli.main([*args, "-o", "custom.zip"]) == 0
    assert (tmp_path / "custom.zip").read_bytes() == destination.read_bytes()
    assert capsys.readouterr().out == ""
    assert sorted(p.name for p in tmp_path.iterdir()) == ["activity-123.zip", "custom.zip"]


def test_download_cli_stdout(
    download_client: GarminPersonalApiClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class BinaryOutput:
        buffer = BytesIO()

        def isatty(self) -> bool:
            return False

    output = BinaryOutput()
    monkeypatch.setattr(cli.sys, "stdout", output)
    assert cli.main(["--api-key", "personal-key", "activity-download", "123", "-o", "-"]) == 0
    assert output.buffer.getvalue() == b"PK\x03\x04binary\xff"


def test_download_cli_refuses_terminal(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(cli.sys.stdout, "isatty", lambda: True)
    assert cli.main(["activity-download", "123", "-o", "-"]) == 1
    assert "terminal" in capsys.readouterr().err


def test_failed_download_write_preserves_existing_file(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    destination = tmp_path / "original.zip"
    destination.write_bytes(b"original")

    def fail_replace(*args: Any) -> None:
        raise OSError("disk error")

    monkeypatch.setattr(Path, "replace", fail_replace)
    with pytest.raises(GarminPersonalApiError, match="disk error"):
        save_download(b"new", destination, overwrite=True)
    assert destination.read_bytes() == b"original"
    assert list(tmp_path.iterdir()) == [destination]


def test_download_file_refuses_dangling_symlink(tmp_path: Path) -> None:
    destination = tmp_path / "link.zip"
    destination.symlink_to(tmp_path / "missing")
    with pytest.raises(GarminPersonalApiError, match="already exists"):
        save_download(b"new", destination)
    assert destination.is_symlink()


@pytest.mark.parametrize("overwrite", ["y", "n"])
def test_interactive_activity_download(
    download_client: GarminPersonalApiClient,
    tmp_path: Path,
    overwrite: str,
) -> None:
    from garmin_personal_api.interactive import _show_activity

    destination = tmp_path / "original.zip"
    destination.write_bytes(b"existing")
    answers = iter(["3", str(destination), overwrite, "b"])
    output, errors = StringIO(), StringIO()
    _show_activity(
        download_client,
        {"activityId": 123},
        input_func=lambda prompt: next(answers),
        output=output,
        error_output=errors,
        color=False,
    )
    expected = b"PK\x03\x04binary\xff" if overwrite == "y" else b"existing"
    assert destination.read_bytes() == expected
    assert "3 download activity file" in " ".join(output.getvalue().split())
    assert errors.getvalue() == ""


def test_interactive_download_default_and_error_recovery(
    download_client: GarminPersonalApiClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from garmin_personal_api.interactive import _show_activity

    monkeypatch.chdir(tmp_path)
    answers = iter(["3", "missing/run.zip", "3", "b", "3", "", "b"])
    output, errors = StringIO(), StringIO()
    _show_activity(
        download_client,
        {"activityId": 123},
        input_func=lambda prompt: next(answers),
        output=output,
        error_output=errors,
        color=False,
    )
    assert (tmp_path / "activity-123.zip").read_bytes() == b"PK\x03\x04binary\xff"
    assert "Cannot save" in errors.getvalue()
    assert "Saved activity-123.zip" in output.getvalue()


def _stub_authenticator(tokens: list[bool]) -> type:
    class StubAuthenticator:
        def __init__(self, **kwargs: Any) -> None:
            self.options = kwargs

        def __enter__(self) -> StubAuthenticator:
            return self

        def __exit__(self, *exc_info: object) -> None:
            pass

        def obtain_token(self, api_key: str, *, force_refresh: bool = False) -> BearerToken:
            assert api_key == "personal-key"
            tokens.append(force_refresh)
            return BearerToken(f"token-{len(tokens)}", expires_at=0)

    return StubAuthenticator


def test_refresh_token_command_forces_a_new_token_without_calling_the_api(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    tokens: list[bool] = []

    def unexpected_client(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("refresh-token must not create a data client")

    monkeypatch.setattr(cli, "PersonalApiAuthenticator", _stub_authenticator(tokens))
    monkeypatch.setattr(cli, "GarminPersonalApiClient", unexpected_client)

    assert cli.main(["--api-key", "personal-key", "refresh-token"]) == 0

    assert tokens == [True]
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Cached a new bearer token that expires at" in captured.err
    assert "token-1" not in captured.err


@pytest.mark.parametrize(
    "source",
    ["explicit-key", "explicit-file", "explicit-default-file", "environment", "default-file"],
)
def test_cli_key_source_precedence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    source: str,
) -> None:
    default_file = tmp_path / "default-key"
    default_file.write_text(
        "personal-key" if source in {"explicit-default-file", "default-file"} else "other-key",
        encoding="utf-8",
    )
    key_file = tmp_path / "explicit-key"
    key_file.write_text(
        "personal-key" if source == "explicit-file" else "other-key", encoding="utf-8"
    )
    monkeypatch.setattr(api_keys, "DEFAULT_API_KEY_FILE", default_file)
    if source == "default-file":
        monkeypatch.delenv("GARMIN_PERSONAL_API_KEY", raising=False)
    else:
        monkeypatch.setenv(
            "GARMIN_PERSONAL_API_KEY", "personal-key" if source == "environment" else "other-key"
        )
    tokens: list[bool] = []
    monkeypatch.setattr(cli, "PersonalApiAuthenticator", _stub_authenticator(tokens))
    argv: list[str] = []
    if source == "explicit-key":
        argv = ["--api-key", "personal-key", "--api-key-file", str(key_file)]
    elif source == "explicit-file":
        argv = ["--api-key-file", str(key_file)]
    elif source == "explicit-default-file":
        argv = ["--api-key-file", str(default_file)]

    assert cli.main([*argv, "refresh-token"]) == 0
    assert tokens == [True]


@pytest.mark.parametrize("file_state", ["missing", "empty", "directory"])
def test_cli_reports_invalid_explicit_key_file_without_falling_back(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    file_state: str,
) -> None:
    key_file = tmp_path / "key"
    if file_state == "empty":
        key_file.write_text(" \n", encoding="utf-8")
    elif file_state == "directory":
        key_file.mkdir()
    monkeypatch.setenv("GARMIN_PERSONAL_API_KEY", "personal-key")
    tokens: list[bool] = []
    monkeypatch.setattr(cli, "PersonalApiAuthenticator", _stub_authenticator(tokens))

    assert cli.main(["--api-key-file", str(key_file), "refresh-token"]) == 1

    assert tokens == []
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Error:" in captured.err
    assert str(key_file) in captured.err


def test_omitted_key_file_option_is_distinct_from_an_explicit_file() -> None:
    assert cli.build_parser().parse_args(["profile-settings"]).api_key_file is None


def test_version_flag_prints_the_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as raised:
        cli.build_parser().parse_args(["--version"])

    assert raised.value.code == 0
    assert __version__ in capsys.readouterr().out


@pytest.mark.parametrize(
    ("option_args", "destination", "expected"),
    [
        (["--api-key", "personal-key"], "api_key", "personal-key"),
        (["--api-key-file", "api-key"], "api_key_file", Path("api-key")),
        (
            ["--bearer-token-cache-file", "bearer-token.json"],
            "bearer_token_cache_file",
            Path("bearer-token.json"),
        ),
        (["--base-url", "https://example.test"], "base_url", "https://example.test"),
        (["--timeout", "12"], "timeout", 12.0),
        (["--quiet"], "quiet", True),
        (["--no-color"], "no_color", True),
    ],
)
def test_shared_options_are_parsed_before_the_command(
    option_args: list[str],
    destination: str,
    expected: object,
) -> None:
    args = cli.build_parser().parse_args([*option_args, "profile-settings"])

    assert getattr(args, destination) == expected


@pytest.mark.parametrize(
    ("argv", "path", "params"),
    [
        (["profile-settings"], "/userprofile-service/userprofile/settings", None),
        (["activity-types"], "/activity-service/activity/activityTypes/simple", None),
        (
            ["effective-weight-goals"],
            f"/goal-service/goal/user/effective/weightgoal/{TODAY}/{TODAY}",
            None,
        ),
        (
            ["weight-measurements"],
            f"/weight-service/weight/range/{TODAY}/{TODAY}",
            {"includeAll": "true"},
        ),
        (
            ["daily-summaries"],
            "/usersummary-service/v2/dailysummaries",
            {"startDate": TODAY, "endDate": TODAY},
        ),
        (
            ["daily-summaries", "--start-date", "2026-08-20", "--end-date", "2026-08-24"],
            "/usersummary-service/v2/dailysummaries",
            {"startDate": "2026-08-20", "endDate": "2026-08-24"},
        ),
        (["hrv"], f"/hrv-service/hrv/{TODAY}", None),
        (
            ["hrv-summaries"],
            f"/hrv-service/hrv/daily/{TODAY}/{TODAY}",
            None,
        ),
        (
            ["vo2-max"],
            f"/metrics-service/metrics/maxmet/daily/{TODAY}/{TODAY}",
            None,
        ),
        (
            [
                "vo2-max",
                "--start-date",
                "2026-08-20",
                "--end-date",
                "2026-08-24",
                "--sport",
                "RUNNING",
                "--sport",
                "CYCLING",
            ],
            "/metrics-service/metrics/maxmet/daily/2026-08-20/2026-08-24",
            {"sport": ["RUNNING", "CYCLING"]},
        ),
        (
            ["wellness-activity-summaries"],
            f"/wellnessactivity-service/activity/summary/range/{TODAY}/{TODAY}",
            None,
        ),
        (["sleep"], "/sleep-service/sleep/dailySleep", {"date": TODAY}),
        (
            ["sleep", "--date", "2026-08-24"],
            "/sleep-service/sleep/dailySleep",
            {"date": "2026-08-24"},
        ),
        (
            ["steps", "--start-date", "2026-08-20", "--end-date", "2026-08-24"],
            "/usersummary-service/stats/steps/daily/2026-08-20/2026-08-24",
            None,
        ),
        (
            ["steps", "--start-date", "2026-08-20"],
            f"/usersummary-service/stats/steps/daily/2026-08-20/{TODAY}",
            None,
        ),
        (
            ["steps", "--end-date", "2026-08-24"],
            f"/usersummary-service/stats/steps/daily/{TODAY}/2026-08-24",
            None,
        ),
        (
            ["body-battery", "--chunks", "3"],
            "/wellness-service/wellness/bodyBattery/reports/daily",
            {"startDate": TODAY, "endDate": TODAY, "chunks": 3},
        ),
        (
            ["menstrual-cycle-day-view", "--date", "2026-08-20", "--today-date", "2026-08-24"],
            "/periodichealth-service/menstrualcycle/dayview/2026-08-20",
            {"todayDate": "2026-08-24"},
        ),
        (
            ["activities"],
            "/activitylist-service/activities/search/activities",
            {"start": 0, "limit": 20},
        ),
        (["activity", "987654321"], "/activity-service/activity/987654321", None),
        (
            ["activity-workouts", "987654321"],
            "/activity-service/activity/987654321/workouts",
            None,
        ),
    ],
)
def test_commands_dispatch_to_client_methods(
    argv: list[str],
    path: str,
    params: dict[str, Any] | None,
) -> None:
    session = StubSession(make_response({"ok": True}))
    client = GarminPersonalApiClient("token", session=session)

    result = cli._execute_command(client, cli.build_parser().parse_args(argv))

    [(method, url, kwargs)] = session.calls
    assert (method, url, kwargs["params"]) == ("GET", f"{DEFAULT_BASE_URL}{path}", params)
    assert result == {"ok": True}


@pytest.mark.parametrize(
    "argv",
    [["steps", "2026-08-20", "2026-08-24"], ["activity"], ["activity-workouts"]],
)
def test_invalid_command_arguments_are_rejected(argv: list[str]) -> None:
    with pytest.raises(SystemExit) as raised:
        cli.build_parser().parse_args(argv)

    assert raised.value.code == 2


def test_activity_types_are_not_available_in_interactive_mode() -> None:
    payload = [{"key": "running"}, {"key": "trail_running", "parent": "running"}]
    session = StubSession(make_response(payload))
    output = StringIO()
    error_output = StringIO()
    answers = iter(["1", "activity-types", "b", "q"])

    assert (
        cli.run_interactive(
            GarminPersonalApiClient("token", session=session),
            input_func=lambda prompt: next(answers),
            output=output,
            error_output=error_output,
            color=False,
        )
        == 0
    )

    assert "Activity Types" not in output.getvalue()
    assert "Invalid selection" in error_output.getvalue()
    assert session.calls == []


def test_direct_activity_types_command_always_fetches_fresh_data() -> None:
    session = StubSession(make_response([{"key": "running"}]))
    client = GarminPersonalApiClient("token", session=session)
    client.get_activity_types()
    session.response = make_response([{"key": "cycling"}])
    args = cli.build_parser().parse_args(["activity-types"])
    for _ in range(2):
        assert cli._execute_command(client, args) == [{"key": "cycling"}]
    assert len(session.calls) == 3


_TYPES_PATH = "/activity-service/activity/activityTypes/simple"
_SEARCH_PATH = "/activitylist-service/activities/search/activities"
_ACTIVITY_TYPES = [
    {"key": "running"},
    {"key": "trail_running", "parent": "running"},
    {"key": "cycling"},
    {"key": "mountain_biking", "parent": "cycling"},
    {"key": "walking"},
]


def _activity_session(
    session: StubSession, answers: list[str], *, client: GarminPersonalApiClient | None = None
) -> tuple[str, str]:
    output, errors = StringIO(), StringIO()
    entered = iter(answers)
    assert (
        cli.run_interactive(
            client or GarminPersonalApiClient("token", session=session),
            input_func=lambda prompt: next(entered),
            output=output,
            error_output=errors,
            color=False,
        )
        == 0
    )
    return output.getvalue(), errors.getvalue()


def _activity_stub(types: object = _ACTIVITY_TYPES, activities: object = None) -> StubSession:
    return StubSession(
        responses={
            f"{DEFAULT_BASE_URL}{_TYPES_PATH}": make_response(types),
            f"{DEFAULT_BASE_URL}{_SEARCH_PATH}": make_response(
                [{"activityId": 123, "activityName": "Morning Run"}]
                if activities is None
                else activities
            ),
        }
    )


@pytest.mark.parametrize(
    ("selection", "filters"),
    [
        (["0"], {}),
        (["1", "0"], {"activityType": "running"}),
        (["1", "1"], {"activityType": "running", "activitySubType": "trail_running"}),
    ],
)
def test_activity_filters_are_selected_before_first_search(
    selection: list[str], filters: dict[str, str]
) -> None:
    session = _activity_stub()
    answers = iter(["activities", *selection, "b", "q"])
    output, errors = StringIO(), StringIO()

    def answer(prompt: str) -> str:
        if prompt == "\nType: ":
            assert not any(url.endswith(_SEARCH_PATH) for _, url, _ in session.calls)
        return next(answers)

    assert cli.run_interactive(
        GarminPersonalApiClient("token", session=session),
        input_func=answer,
        output=output,
        error_output=errors,
        color=False,
    ) == 0
    assert errors.getvalue() == ""
    assert [url for _, url, _ in session.calls] == [
        f"{DEFAULT_BASE_URL}{_TYPES_PATH}",
        f"{DEFAULT_BASE_URL}{_SEARCH_PATH}",
    ]
    assert session.calls[1][2]["params"] == {"start": 0, "limit": 30, **filters}


@pytest.mark.parametrize("selection", [["b"], ["1", "b"], ["q"], ["1", "q"]])
def test_cancel_or_quit_before_first_activity_search(selection: list[str]) -> None:
    session = _activity_stub()
    _, errors = _activity_session(session, ["activities", *selection, "q"])
    assert errors == ""
    assert len(session.calls) == 1
    assert session.calls[0][1].endswith(_TYPES_PATH)


def test_activity_type_cache_shared_by_browser_visits_and_filters() -> None:
    session = _activity_stub()
    output, errors = _activity_session(
        session,
        [
            "activities",
            "0",
            "f",
            "1",
            "1",  # running / trail_running
            "f",
            "2",
            "0",  # cycling / All subtypes
            "f",
            "2",
            "1",  # cycling / mountain_biking
            "f",
            "3",  # walking has no subtypes
            "f",
            "0",  # All activities
            "b",
            "activities",
            "0",
            "b",
            "q",
        ],
    )
    assert errors == ""
    assert sum(url.endswith(_TYPES_PATH) for _, url, _ in session.calls) == 1
    searches = [kwargs["params"] for _, url, kwargs in session.calls if url.endswith(_SEARCH_PATH)]
    base = {"start": 0, "limit": 30}
    assert searches == [
        base,
        {**base, "activityType": "running", "activitySubType": "trail_running"},
        {**base, "activityType": "cycling"},
        {**base, "activityType": "cycling", "activitySubType": "mountain_biking"},
        {**base, "activityType": "walking"},
        base,
        base,
    ]
    assert "Filter: running / trail_running" in output
    assert "Filter: cycling / mountain_biking" in output
    assert "Filter: All activities" in output


def test_activity_type_cache_is_scoped_to_session_even_with_same_client() -> None:
    session = _activity_stub()
    client = GarminPersonalApiClient("token", session=session)
    for _ in range(2):
        _, errors = _activity_session(
            session, ["activities", "0", "b", "activities", "0", "b", "q"], client=client
        )
        assert errors == ""
    assert sum(url.endswith(_TYPES_PATH) for _, url, _ in session.calls) == 2


@pytest.mark.parametrize("types", [[], _ACTIVITY_TYPES])
def test_empty_activity_search_keeps_filter_navigation_and_caches_empty_types(
    types: object,
) -> None:
    session = _activity_stub(types=types, activities=[])
    output, errors = _activity_session(
        session, ["activities", "0", "f", "0", "f", "0", "b", "q"]
    )
    assert errors == ""
    assert output.count("No activities found.") == 3
    assert "f  filter by activity type" in output
    assert sum(url.endswith(_TYPES_PATH) for _, url, _ in session.calls) == 1
    assert sum(url.endswith(_SEARCH_PATH) for _, url, _ in session.calls) == 3


@pytest.mark.parametrize("cancel", [["b"], ["1", "b"]])
def test_canceling_activity_filter_preserves_page_and_results(cancel: list[str]) -> None:
    activities = [{"activityId": n, "activityName": f"Run {n}"} for n in range(12)]
    session = _activity_stub(activities=activities)
    output, errors = _activity_session(
        session, ["activities", "0", "n", "f", *cancel, "1", "b", "b", "q"]
    )
    assert errors == ""
    assert '"activityId": 10' in output
    assert sum(url.endswith(_SEARCH_PATH) for _, url, _ in session.calls) == 1


def test_activity_filter_resets_page_and_restricts_subtypes() -> None:
    from garmin_personal_api.interactive import _choose_activity_filters

    output, errors = StringIO(), StringIO()
    answers = iter(["99", "1", "2", "1"])
    assert _choose_activity_filters(
        _ACTIVITY_TYPES,
        input_func=lambda prompt: next(answers),
        output=output,
        error_output=errors,
        color=False,
    ) == ("running", "trail_running")
    parents, children = output.getvalue().split("Activity subtype | running", maxsplit=1)
    assert "trail_running" not in parents
    assert "mountain_biking" not in parents
    assert "trail_running" in children
    assert "mountain_biking" not in children
    assert errors.getvalue().count("Invalid selection") == 2

    session = _activity_stub(
        activities=[{"activityId": n, "activityName": f"Run {n}"} for n in range(12)]
    )
    output, errors_text = _activity_session(
        session, ["activities", "0", "n", "f", "1", "1", "1", "b", "b", "q"]
    )
    assert errors_text == ""
    assert '"activityId": 0' in output


@pytest.mark.parametrize("quit_answers", [["q"], ["1", "q"]])
def test_quit_from_either_activity_filter_selector(quit_answers: list[str]) -> None:
    session = _activity_stub()
    output, errors = _activity_session(session, ["activities", "0", "f", *quit_answers])
    assert errors == ""
    assert "Goodbye." in output
    assert sum(url.endswith(_SEARCH_PATH) for _, url, _ in session.calls) == 1


@pytest.mark.parametrize(
    "payload",
    [
        None,
        {},
        ["running"],
        [{"parent": "running"}],
        [{"key": "running"}, {"key": "running"}],
        [{"key": "child", "parent": "missing"}],
        [{"key": "running", "parent": 42}],
        [
            {"key": "running"},
            {"key": "child", "parent": "running"},
            {"key": "grandchild", "parent": "child"},
        ],
    ],
)
def test_activity_filter_reports_malformed_metadata_without_searching(payload: object) -> None:
    session = _activity_stub(types=payload)
    _, errors = _activity_session(session, ["activities", "q"])
    assert "Error: Activity types" in errors
    assert sum(url.endswith(_SEARCH_PATH) for _, url, _ in session.calls) == 0


@pytest.mark.parametrize("failure", ["types", "search"])
def test_activity_filter_failure_preserves_state_and_allows_retry(
    failure: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _activity_stub()
    original = session._response_for
    failed = False
    search_count = 0

    def response_for(url: str) -> Any:
        nonlocal failed, search_count
        if url.endswith(_SEARCH_PATH):
            search_count += 1
        should_fail = (
            url.endswith(_TYPES_PATH)
            if failure == "types"
            else url.endswith(_SEARCH_PATH) and search_count == 3
        )
        if should_fail and not failed:
            failed = True
            return make_response({"error": "failed"}, status_code=500)
        return original(url)

    monkeypatch.setattr(session, "_response_for", response_for)
    if failure == "types":
        answers = ["activities", "activities", "1", "1", "b", "q"]
    else:
        answers = [
            "activities",
            "0",
            "f",
            "1",
            "1",
            "f",
            "2",
            "1",  # second filter fails
            "1",
            "b",
            "f",
            "2",
            "1",
            "b",
            "q",
        ]
    output, errors = _activity_session(session, answers)
    assert errors.count("HTTP 500") == 1
    assert "Morning Run" in output
    if failure == "search":
        assert output.count("Filter: running / trail_running") == 3
        assert '"activityId": 123' in output
        assert "Filter: cycling / mountain_biking" in output
    assert sum(url.endswith(_TYPES_PATH) for _, url, _ in session.calls) == (
        2 if failure == "types" else 1
    )


@pytest.mark.parametrize(
    ("parent", "child"),
    [("running", "trail_running"), ("running", "mountain_biking"), (None, "unknown"), ("", "")],
)
def test_activity_subtype_cli_and_library_forward_without_validation_or_cache(
    parent: str | None, child: str
) -> None:
    session = StubSession(make_response([]))
    client = GarminPersonalApiClient("token", session=session)
    argv = ["activities", "--activity-sub-type", child]
    if parent is not None:
        argv += ["--activity-type", parent]
    for _ in range(2):
        cli._execute_command(client, cli.build_parser().parse_args(argv))
        client.search_activities(activity_type=parent, activity_sub_type=child)
    assert len(session.calls) == 4
    expected: dict[str, str | int] = {"start": 0, "limit": 20, "activitySubType": child}
    if parent is not None:
        expected["activityType"] = parent
    for _, url, kwargs in session.calls:
        assert url.endswith(_SEARCH_PATH)
        assert kwargs["params"] == expected


def test_activity_subtype_api_errors_are_not_locally_rejected() -> None:
    session = StubSession(make_response({"error": "invalid pair"}, status_code=400))
    client = GarminPersonalApiClient("token", session=session)
    with pytest.raises(HttpError):
        cli._execute_command(
            client,
            cli.build_parser().parse_args(["activities", "--activity-sub-type", "unknown"]),
        )
    assert len(session.calls) == 1
    assert session.calls[0][2]["params"]["activitySubType"] == "unknown"


def test_activity_type_cache_survives_category_navigation_and_token_refresh() -> None:
    session = _activity_stub()
    output, errors = StringIO(), StringIO()
    answers = iter(["1", "1", "0", "b", "b", "5", "1", "1", "0", "b", "b", "q"])
    refreshes: list[bool] = []
    assert (
        cli.run_interactive(
            GarminPersonalApiClient("token", session=session),
            input_func=lambda prompt: next(answers),
            output=output,
            error_output=errors,
            color=False,
            refresh_token=lambda: refreshes.append(True),
        )
        == 0
    )
    assert errors.getvalue() == ""
    assert refreshes == [True]
    assert sum(url.endswith(_TYPES_PATH) for _, url, _ in session.calls) == 1
    assert len(session.calls) == 3
    assert output.getvalue().count("GET ") == 3


def test_activity_type_lookup_retries_failed_fetch(monkeypatch: pytest.MonkeyPatch) -> None:
    session = _activity_stub()
    original = session._response_for
    responses = iter(
        [
            make_response({"error": "failed"}, status_code=500),
            make_response([]),
        ]
    )
    monkeypatch.setattr(
        session, "_response_for",
        lambda url: next(responses) if url.endswith(_TYPES_PATH) else original(url),
    )
    output, errors = _activity_session(
        session, ["activities", "activities", "0", "b", "activities", "0", "b", "q"]
    )
    assert errors.count("HTTP 500") == 1
    assert sum(url.endswith(_TYPES_PATH) for _, url, _ in session.calls) == 2
    assert output.count("GET ") == 4


def test_activity_commands_are_excluded_from_the_interactive_menu() -> None:
    output = StringIO()
    error_output = StringIO()
    answers = iter(["activity", "activity-workouts", "q"])

    cli.run_interactive(
        GarminPersonalApiClient("token", session=StubSession()),
        input_func=lambda prompt: next(answers),
        output=output,
        error_output=error_output,
        color=False,
    )

    assert "Activity Details" not in output.getvalue()
    assert "Activity Workouts" not in output.getvalue()
    assert error_output.getvalue().count("Invalid selection") == 2


def test_interactive_vo2_max_accepts_sport_filters() -> None:
    session = StubSession(make_response({"ok": True}))
    output = StringIO()
    answers = iter(["vo2-max", "2026-08-20", "2026-08-24", "RUNNING, CYCLING", "q"])

    cli.run_interactive(
        GarminPersonalApiClient("token", session=session),
        input_func=lambda prompt: next(answers),
        output=output,
        error_output=StringIO(),
        color=False,
    )

    [(method, url, kwargs)] = session.calls
    assert method == "GET"
    assert url.endswith("/metrics-service/metrics/maxmet/daily/2026-08-20/2026-08-24")
    assert kwargs["params"] == {"sport": ["RUNNING", "CYCLING"]}
    assert '"ok": true' in output.getvalue()


def test_main_executes_a_command(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    tokens: list[bool] = []
    authenticators: list[Any] = []
    stub_authenticator = _stub_authenticator(tokens)

    def make_authenticator(**kwargs: Any) -> Any:
        authenticators.append(stub_authenticator(**kwargs))
        return authenticators[-1]

    session = StubSession(make_response({"ok": True}))
    client = GarminPersonalApiClient("unused", session=session)
    client_tokens: list[str] = []
    client_options: list[dict[str, Any]] = []

    class StubClient:
        def __init__(self, bearer_token: str, **kwargs: Any) -> None:
            client_tokens.append(bearer_token)
            client_options.append(kwargs)

        def __enter__(self) -> GarminPersonalApiClient:
            return client

        def __exit__(self, *exc_info: object) -> None:
            pass

    monkeypatch.setattr(cli, "PersonalApiAuthenticator", make_authenticator)
    monkeypatch.setattr(cli, "GarminPersonalApiClient", StubClient)
    cache_file = tmp_path / "bearer-token.json"

    exit_code = cli.main(
        [
            "--api-key",
            "personal-key",
            "--bearer-token-cache-file",
            str(cache_file),
            "--base-url",
            "https://example.test",
            "daily-summaries",
            "--start-date",
            "2026-08-24",
            "--end-date",
            "2026-08-24",
        ]
    )

    assert exit_code == 0
    assert authenticators[0].options["bearer_token_cache_file"] == cache_file
    assert authenticators[0].options["base_url"] == "https://example.test"
    assert client_tokens == ["token-1"]
    assert client_options[0]["base_url"] == "https://example.test"
    [(_, url, kwargs)] = session.calls
    assert url.endswith("/usersummary-service/v2/dailysummaries")
    assert kwargs["params"] == {"startDate": "2026-08-24", "endDate": "2026-08-24"}
    assert json.loads(capsys.readouterr().out) == {"ok": True}


def test_main_reports_errors(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    class FailingClient:
        def __init__(self, bearer_token: str, **kwargs: Any) -> None:
            pass

        def __enter__(self) -> FailingClient:
            return self

        def __exit__(self, *exc_info: object) -> None:
            pass

        def get(self, path: str, **kwargs: Any) -> None:
            raise HttpError(status_code=500, method="GET", url="/x", response_text="boom")

    monkeypatch.setattr(cli, "PersonalApiAuthenticator", _stub_authenticator([]))
    monkeypatch.setattr(cli, "GarminPersonalApiClient", FailingClient)

    assert cli.main(["--api-key", "personal-key", "profile-settings"]) == 1
    assert "Error: GET /x returned HTTP 500: boom" in capsys.readouterr().err


def test_interactive_menu_shows_the_request_and_invokes_the_client() -> None:
    session = StubSession(make_response({"ok": True}))
    output = StringIO()
    answers = iter(["stress", "2026-08-20", "2026-08-24", "q"])

    exit_code = cli.run_interactive(
        GarminPersonalApiClient("token", session=session),
        input_func=lambda prompt: next(answers),
        output=output,
        error_output=StringIO(),
        color=False,
    )

    path = "/usersummary-service/stats/stress/daily/2026-08-20/2026-08-24"
    assert exit_code == 0
    assert session.calls[0][1].endswith(path)
    assert f"> GET {path}" in output.getvalue()


def test_main_forces_token_refresh_from_interactive_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tokens: list[bool] = []
    updated_tokens: list[str] = []

    class StubClient:
        def __init__(self, bearer_token: str, **kwargs: Any) -> None:
            assert bearer_token == "token-1"

        def __enter__(self) -> StubClient:
            return self

        def __exit__(self, *exc_info: object) -> None:
            pass

        def update_bearer_token(self, bearer_token: str) -> None:
            updated_tokens.append(bearer_token)

    def fake_run_interactive(client: StubClient, **kwargs: Any) -> int:
        kwargs["refresh_token"]()
        return 0

    monkeypatch.setattr(cli, "_ensure_interactive_dependency", lambda: True)
    monkeypatch.setattr(cli, "PersonalApiAuthenticator", _stub_authenticator(tokens))
    monkeypatch.setattr(cli, "GarminPersonalApiClient", StubClient)
    monkeypatch.setattr(cli, "run_interactive", fake_run_interactive)

    assert cli.main(["--api-key", "personal-key", "--no-color"]) == 0
    assert tokens == [False, True]
    assert updated_tokens == ["token-2"]

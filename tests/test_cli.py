from typer.testing import CliRunner

from nifty.cli import DISCLAIMER, app

runner = CliRunner()


def test_help_shows_disclaimer() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert DISCLAIMER in " ".join(result.output.split())  # help text wraps


def test_show_config() -> None:
    result = runner.invoke(app, ["show-config"])
    assert result.exit_code == 0
    assert "Development data ends: 2025-12-06" in result.output

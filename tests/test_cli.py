from exit_manager.cli import main


def test_check_passes_for_a_stop_inside_the_buffer(capsys):
    assert main(["check", "--side", "long", "--entry", "100", "--stop", "97", "--equity", "1000"]) == 0
    out = capsys.readouterr().out
    assert "estimated liquidation" in out and "contracts" in out


def test_check_refuses_a_stop_too_close_to_liquidation(capsys):
    assert main(["check", "--side", "long", "--entry", "100", "--stop", "91"]) == 2


def test_leverage_override_changes_liquidation(capsys):
    main(["--leverage", "5", "check", "--side", "long", "--entry", "100", "--stop", "97"])
    assert "leverage 5x" in capsys.readouterr().out


def test_doctor_never_prints_secret_values(capsys, monkeypatch):
    monkeypatch.setenv("DELTA_API_KEY", "super-secret-key-value")
    monkeypatch.setenv("DELTA_API_SECRET", "super-secret-secret-value")
    assert main(["doctor"]) == 0
    out = capsys.readouterr().out
    assert "super-secret" not in out
    assert "credentials:" in out

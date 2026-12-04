from bondengine.cli import main

ARGS = ["--coupon", "5.75", "--issue", "2007-11-15", "--maturity", "2017-11-15", "--settlement", "2008-02-15"]


def test_cli_prices_excel_example(capsys):
    assert main(ARGS + ["--yield", "6.5"]) == 0
    out = capsys.readouterr().out
    assert "Clean price        : 94.634362" in out and "Accrued interest   : 1.437500" in out


def test_cli_solves_yield_from_price(capsys):
    assert main(ARGS + ["--price", "94.63436162"]) == 0
    assert "Yield (ytm)        : 6.500000" in capsys.readouterr().out


def test_cli_reports_errors_without_traceback(capsys):
    assert main(["--coupon", "5", "--issue", "2020-01-01", "--maturity", "2025-01-01",
                 "--settlement", "2026-01-01", "--yield", "5"]) == 2
    assert "error:" in capsys.readouterr().err

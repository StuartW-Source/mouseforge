"""Sensitivity calculator: eDPI, cm/360, conversion between games, the CLI and the dialog."""

import contextlib
import io
import os
import sys

from _common import Checker, isolate

isolate()
check = Checker()
from mouseforge import profiles, sens  # noqa: E402

near = lambda a, b, tol=0.01: abs(a - b) <= tol * max(1, abs(b))  # noqa: E731
check("CS2 at 800 DPI, sens 1 = 52 cm per 360°", near(sens.cm_per_360(800, 1, sens.YAW["cs2"]), 51.95))
check("eDPI", sens.edpi(800, 1.5) == 1200)
check("CS2 -> Valorant divides by ~3.18", near(sens.convert(1.0, 0.022, 0.07, 800), 0.3143))
check("CS2 -> Overwatch multiplies by ~3.33", near(sens.convert(1.0, 0.022, 0.0066, 800), 3.3333))
check("changing DPI keeps the turn distance",
      near(sens.cm_per_360(1600, sens.convert(1.0, 0.022, 0.022, 800, 1600), 0.022), sens.cm_per_360(800, 1.0, 0.022)))
check("sensitivity for a distance round-trips",
      near(sens.cm_per_360(800, sens.sens_for_cm(35, 800, 0.07), 0.07), 35))
check("game lookup: key, name part, custom yaw", sens.game_yaw("valorant") == 0.07 and
      sens.game_yaw("Apex") == 0.022 and sens.game_yaw("0.05") == 0.05)
for bad in ("fortnite", "-1", ""):
    try:
        sens.game_yaw(bad)
        check(f"unknown game refused: {bad!r}", False)
    except ValueError:
        check(f"unknown game refused: {bad!r}", True)
try:
    sens.cm_per_360(0, 1, 0.022)
    check("zero DPI refused", False)
except ValueError:
    check("zero DPI refused", True)
check("readable numbers", sens.nice(3.333333) == "3.333" and sens.nice(0.31428) == "0.3143" and sens.nice(2.0) == "2")
prof = {"hardware": {"dpi_stages": [{"dpi": 400}, {"dpi": 1600}], "active_stage": 2},
        "motion": {"sensitivity": 0.5}}
check("effective DPI from a profile: active stage and multiplier", sens.effective_dpi(prof) == (1600, 0.5))
check("no DPI known", sens.effective_dpi({}) == (None, 1.0))

# --- CLI --------------------------------------------------------------------------------------------
from mouseforge import cli, devices  # noqa: E402

devices.detect = lambda *a, **k: []


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = cli.main(["sens", *argv])
    return rc, out.getvalue()


rc, out = run("cs2", "1", "--dpi", "800", "--to", "valorant")
check("CLI: cm/360 and converted sensitivity", rc == 0 and "52.0 cm" in out and "Valorant: sensitivity 0.3143" in out, out)
rc, out = run("valorant", "--cm", "35", "--dpi", "800")
check("CLI: sensitivity for a distance", "0.4665" in out, out)
rc, out = run("games")
check("CLI: game list", "valorant" in out and "0.0066" in out)
try:
    run("cs2", "1")
    check("CLI: no DPI known -> asks for --dpi", False)
except SystemExit as e:
    check("CLI: no DPI known -> asks for --dpi", "--dpi" in str(e.code))

# --- dialog ---------------------------------------------------------------------------------------
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
from mouseforge.gui.sens_dialog import CUSTOM, SensDialog  # noqa: E402

d = SensDialog(None, 1600, 0.5, {"valorant"})
check("dialog: effective DPI = stage × multiplier", d.dpi.value() == 800)
check("dialog: installed games listed first", d.game.currentData() == "valorant" and "(installed)" in d.game.currentText())
d.game.setCurrentIndex(d.game.findData("cs2")); d.sens.setValue(1.0)
d.to_game.setCurrentIndex(d.to_game.findData("valorant"))
check("dialog: results", "52.0 cm" in d.result.text() and "eDPI <b>800</b>" in d.result.text() and
      d._converted_text == "0.3143", (d.result.text(), d._converted_text))
d.to_dpi.setValue(1600)
check("dialog: other DPI halves the converted sensitivity", d._converted_text == "0.1571", d._converted_text)
d.copy.click()
check("dialog: copy puts the number on the clipboard", QApplication.clipboard().text() == "0.1571")
d.game.setCurrentIndex(d.game.findData(CUSTOM)); d.yaw.setValue(0.044)
check("dialog: custom yaw shows its box and is used", not d.yaw.isHidden() and "26.0 cm" in d.result.text(),
      d.result.text())
check.finish()

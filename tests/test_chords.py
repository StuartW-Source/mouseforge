"""Chorded buttons: two buttons together, through the real remap service, plus storage, CLI and dialogs."""

import os
import sys
import time

from _common import Checker, isolate

isolate()
check = Checker()
from mouseforge import chords, devices, profiles  # noqa: E402
from mouseforge.remap import actions  # noqa: E402

PLAY = {"type": "keys", "keys": ["KEY_PLAYPAUSE"]}
# --- cleaning ---------------------------------------------------------------------------------------
c = chords.clean([{"buttons": ["BTN_SIDE", "BTN_EXTRA"], "action": PLAY},
                  {"buttons": ["BTN_EXTRA", "BTN_SIDE"], "action": {"type": "disabled"}},   # same pair
                  {"buttons": ["BTN_SIDE", "BTN_SIDE"], "action": PLAY},
                  {"buttons": ["BTN_SIDE", "WHEEL_UP"], "action": PLAY},
                  {"buttons": ["BTN_LEFT", "BTN_RIGHT"], "action": {"type": "layer"}},
                  {"buttons": ["BTN_LEFT", "BTN_RIGHT"], "action": PLAY, "ms": 999}, "junk"])
check("clean: pairs sorted, duplicates / same button / wheels / shift dropped, window capped",
      c == [{"buttons": ["BTN_EXTRA", "BTN_SIDE"], "action": PLAY},
            {"buttons": ["BTN_LEFT", "BTN_RIGHT"], "action": PLAY, "ms": chords.MAX_MS}], c)
check("names and label", chords.names(c) == {"BTN_EXTRA", "BTN_SIDE", "BTN_LEFT", "BTN_RIGHT"} and
      chords.label(c[0]).count("+") == 1)
profiles.save("1234-5678", "P", buttons={}, chords=c + ["bad"])
check("profiles store chords (cleaned) and keep them on later saves",
      profiles.load("1234-5678", "P")["chords"] == c and
      (profiles.save("1234-5678", "P", buttons={"BTN_MIDDLE": PLAY}) and profiles.load("1234-5678", "P")["chords"] == c))
check("duplicate copies chords", profiles.load("1234-5678", profiles.duplicate("1234-5678", "P"))["chords"] == c)
from mouseforge.remap import daemon  # noqa: E402
check("a profile with only chords still needs the service", daemon.wants_session({"chords": c}))

# --- live, through the service --------------------------------------------------------------------
if not os.access("/dev/uinput", os.W_OK):   # CI runners can't create virtual input devices
    print("SKIP live checks: /dev/uinput not writable")
else:
    from evdev import ecodes as e
    from remap_harness import Harness
    K = e.EV_KEY
    h = Harness({"BTN_SIDE": {"type": "keys", "keys": ["KEY_F13"]}}, source_name="mfchord-src",
                extra={"chords": [{"buttons": ["BTN_SIDE", "BTN_EXTRA"], "action": PLAY},
                                  {"buttons": ["BTN_MIDDLE", "BTN_RIGHT"], "action": {"type": "keys", "keys": ["KEY_F20"]},
                                   "ms": 150}]})
    try:
        send, drain = h.send, h.drain
        send((K, e.BTN_SIDE, 1)); time.sleep(0.02); send((K, e.BTN_EXTRA, 1)); g = drain()
        check("both pressed together -> chord action starts", g == [("KEY_PLAYPAUSE", 1)], g)
        send((K, e.BTN_EXTRA, 0)); g = drain()
        check("first release ends it", g == [("KEY_PLAYPAUSE", 0)], g)
        send((K, e.BTN_SIDE, 0)); g = drain()
        check("second release does nothing (no stray F13 / forward)", g == [], g)

        send((K, e.BTN_EXTRA, 1)); time.sleep(0.02); send((K, e.BTN_SIDE, 1)); g = drain()
        check("either order works", g == [("KEY_PLAYPAUSE", 1)], g)
        send((K, e.BTN_SIDE, 0)); send((K, e.BTN_EXTRA, 0)); drain()

        send((K, e.BTN_SIDE, 1)); time.sleep(0.02); send((K, e.BTN_SIDE, 0)); g = drain()
        check("quick click alone -> its own action (remapped to F13)", g == [("KEY_F13", 1), ("KEY_F13", 0)], g)
        send((K, e.BTN_EXTRA, 1)); g1 = drain(0.2)
        check("held alone -> own press once the window passes", g1 == [("BTN_EXTRA", 1)], g1)
        send((K, e.BTN_SIDE, 1)); g2 = drain()
        check("partner after the window -> no chord, its own action", g2 == [("KEY_F13", 1)], g2)
        send((K, e.BTN_SIDE, 0)); send((K, e.BTN_EXTRA, 0)); g = drain()
        check("both release normally", sorted(g) == sorted([("KEY_F13", 0), ("BTN_EXTRA", 0)]), g)

        t0 = time.monotonic()
        send((K, e.BTN_SIDE, 1)); g = drain(0.03)
        check("the press is held back while waiting for a partner", g == [], g)
        send((K, e.BTN_LEFT, 1)); g = drain()
        check("an unrelated button: the waiting one acts first, in order",
              g == [("KEY_F13", 1), ("BTN_LEFT", 1)], g)
        send((K, e.BTN_LEFT, 0)); send((K, e.BTN_SIDE, 0)); drain()

        send((K, e.BTN_MIDDLE, 1)); time.sleep(0.11); send((K, e.BTN_RIGHT, 1)); g = drain()
        check("custom 150 ms window catches a slower partner", g == [("KEY_F20", 1)], g)
        send((K, e.BTN_RIGHT, 0)); send((K, e.BTN_MIDDLE, 0)); g = drain()
        check("unmapped chord buttons don't leak clicks", g == [("KEY_F20", 0)], g)
        send((K, e.BTN_RIGHT, 1)); time.sleep(0.01); send((K, e.BTN_RIGHT, 0)); g = drain()
        check("unmapped chord button alone still clicks", g == [("BTN_RIGHT", 1), ("BTN_RIGHT", 0)], g)
        send((K, e.BTN_LEFT, 1)); send((K, e.BTN_LEFT, 0)); g = drain()
        check("buttons in no chord aren't delayed", g == [("BTN_LEFT", 1), ("BTN_LEFT", 0)], g)
    finally:
        log = h.stop()
    check("service logged no errors", "Traceback" not in log, log[-1500:])

# --- CLI --------------------------------------------------------------------------------------------
from mouseforge import cli  # noqa: E402

class M:   # the CLI only needs these; a real Mouse computes buttons from its event nodes
    id, name = "1234-5678", "Test mouse"
    buttons = [("BTN_LEFT", "Left"), ("BTN_RIGHT", "Right"), ("BTN_SIDE", "Back"), ("BTN_EXTRA", "Forward")]


mouse = M()
cli._pick = lambda args: mouse
profiles.set_active(mouse.id, "P")
check("CLI: chord add", cli.main(["chord", "add", "forward", "back", "keys:mute", "--ms", "90"]) == 0 and
      {"buttons": ["BTN_EXTRA", "BTN_SIDE"], "action": {"type": "keys", "keys": ["KEY_MUTE"]}, "ms": 90}
      in profiles.load(mouse.id, "P")["chords"])
for argv, words in ((["chord", "add", "back", "back", "keys:a"], "different"),
                    (["chord", "add", "back", "forward", "layer"], "can't be"),
                    (["chord", "add", "back", "BTN_FAKE", "keys:a"], "no button"),
                    (["chord", "remove", "left", "back"], "no chord")):
    try:
        cli.main(argv)
        check(f"CLI refuses {argv[2:]}", False)
    except SystemExit as x:
        check(f"CLI refuses {argv[2:]}", words in str(x.code), x.code)
check("CLI: chord list", cli.main(["chord", "list"]) == 0)
check("CLI: chord remove", cli.main(["chord", "remove", "back", "forward"]) == 0 and
      not any(ch["buttons"] == ["BTN_EXTRA", "BTN_SIDE"] for ch in profiles.load(mouse.id, "P")["chords"]))

# --- dialogs --------------------------------------------------------------------------------------
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtWidgets import QApplication, QDialogButtonBox  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
from mouseforge.gui.action_dialog import ActionDialog  # noqa: E402
from mouseforge.gui.chord_dialog import ChordDialog  # noqa: E402

ad = ActionDialog(None, "Back + Forward", None, [], 3, chord=True)
types = {ad.type.itemData(i) for i in range(ad.type.count())}
check("chord action list has no default / shift / gesture / tap-hold", not (types & chords.NOT_FOR_CHORDS) and
      {"keys", "macro", "sniper"} <= types, types)
inputs = [("BTN_LEFT", "Left"), ("BTN_RIGHT", "Right"), ("BTN_SIDE", "Back"), ("BTN_EXTRA", "Forward"),
          ("WHEEL_UP", "Wheel up")]
d = ChordDialog(None, inputs, None, {("BTN_EXTRA", "BTN_SIDE")}, [], 3)
ok = d.box.button(QDialogButtonBox.StandardButton.Ok)
check("dialog: wheels not offered; needs an action first",
      d.a.findData("WHEEL_UP") < 0 and not ok.isEnabled() and "Set" in d.warn.text())
d.action = PLAY
d.a.setCurrentIndex(d.a.findData("BTN_SIDE")); d.b.setCurrentIndex(d.b.findData("BTN_EXTRA"))
check("dialog: pair already used is refused", not ok.isEnabled() and "already" in d.warn.text())
d.b.setCurrentIndex(d.b.findData("BTN_SIDE"))
check("dialog: same button twice refused", not ok.isEnabled())
d.b.setCurrentIndex(d.b.findData("BTN_RIGHT")); d.ms.setValue(100); d._accept()
check("dialog: result", d.result == {"buttons": ["BTN_RIGHT", "BTN_SIDE"], "action": PLAY, "ms": 100}, d.result)
check.finish()

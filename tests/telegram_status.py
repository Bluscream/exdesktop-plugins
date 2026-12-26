"""Tests Telegram Status in exDesktop's real plugin host with a fake client.

Usage: <exDesktop>/python/python.exe -X utf8 -B tests/telegram_status.py <exDesktop>/python/extera [--live]
"""

import json
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent / "telegram_status.plugin"
sys.path.insert(0, sys.argv[1])

sent, toasts, copied, commands = [], [], [], []
extera = types.ModuleType("_extera")
extera.send_message = lambda *args: sent.append(args)
extera.copy = copied.append
extera.connection_state = lambda: 3
extera.current_topic = lambda: 77
extera.current_peer = lambda: -5
extera.sbx_owner = extera.sbx_push = extera.sbx_pop = None
extera.__getattr__ = lambda name: (lambda *args: None)
sys.modules["_extera"] = extera

import extera_host  # noqa: E402
import plugin_guard  # noqa: E402


def run_on_main(callback, *args):
    with extera_host._plugin_context("telegram_status"):
        callback()


extera.run_on_main = run_on_main
host_dir = Path(tempfile.mkdtemp())
extera_host._init({"plugins": str(host_dir / "plugins"), "settings": str(host_dir / "settings"), "lang": "en",
                   "client_version": "7.5.4.1", "unknown_sources": True, "sandbox_off": True})
NOW = int(time.time())
DATA = {"last_refresh": NOW - 130, "status": [
    {"dc_id": 1, "ping": 131, "dc_status": 2, "last_down": NOW - 3 * 86400, "last_lag": NOW - 60},
    {"dc_id": 2, "ping": 38, "dc_status": 1, "last_down": 0, "last_lag": NOW - 7200},
    {"dc_id": 3, "ping": 137, "dc_status": 1, "last_down": 0, "last_lag": 0},
    {"dc_id": 4, "ping": 0, "dc_status": 0, "last_down": NOW - 60, "last_lag": 0},
    {"dc_id": 5, "ping": 176, "dc_status": 1, "last_down": 0, "last_lag": 0}]}

findings = plugin_guard.scan(str(PLUGIN))["findings"]
assert not findings, findings
info = extera_host._install({"path": str(PLUGIN)})
record = extera_host._records["telegram_status"]
assert record.instance is not None and not info.get("error"), info
module = sys.modules["telegram_status"]
real_fetch = module.fetch
module.BulletinHelper = types.SimpleNamespace(show_error=toasts.append)


def send(text, reply=0):
    return extera_host._send_hook({"peer": -5, "text": text, "reply_to": reply})["strategy"]


def wait_for(condition):
    deadline = time.time() + 15
    while time.time() < deadline and not condition():
        time.sleep(0.02)
    assert condition()


def test_command():
    asked = []
    module.fetch = lambda own: asked.append(own) or module.Report(DATA, {2: 14} if own else {})
    assert send("hello .status") == "default" and send("") == "default"
    assert send(" .Status ") == "cancel"
    wait_for(lambda: sent)
    peer, text, entities, reply = sent.pop()
    print(text)
    assert (peer, entities, reply) == (-5, "[]", 77), (peer, entities, reply)
    assert text.splitlines() == [
        "Telegram status: 1 down, 1 slow", "🟢 DC2 Amsterdam: Online, 🟩 38 ms, last lag 2 h ago",
        "🔴 DC4 Amsterdam: Down, last outage 1 min ago", "🟡 DC1 Miami: Slow, 🟧 131 ms, last outage 3 d ago",
        "🟢 DC3 Miami: Online, 🟧 137 ms", "🟢 DC5 Singapore: Online, 🟥 176 ms", "Checked 2 min ago by OctoGram"]
    extera_host.set_setting(record.id, "share_own", True)
    extera_host.set_setting(record.id, "commands", "/status")
    assert send(".status") == "default" and send("/status", 9) == "cancel"
    wait_for(lambda: sent)
    _, text, _, reply = sent.pop()
    assert reply == 9 and "🟩 38 ms, 🟩 14 ms from me" in text and asked == [False, True]


def test_failure_sends_nothing():
    def broken(own):
        raise module.requests.ConnectionError()
    module.fetch = broken
    assert send("/status") == "cancel"
    wait_for(lambda: toasts)
    assert not sent and "nothing was sent" in toasts[-1]


def test_window():
    module.fetch = lambda own: module.Report(DATA, {1: 116, 2: 14, 3: 111, 4: None, 5: 163})
    sheets = []
    ui = module.exd_ui.md3
    real_show = ui.show
    ui.show = lambda title, *items: sheets.append(items) or real_show(title, *items)
    [item] = extera_host._menu_list({"type": "DRAWER_MENU"})
    extera_host._menu_click({"id": item["id"], "context": {}})
    summary, _, card, _, connection, buttons = sheets[0]
    rows = [card.getChildAt(i) for i in range(card.getChildCount())]
    wait_for(lambda: summary._props["title"] == "1 down, 1 slow")
    assert connection._props["value"] == "Connected" and len(rows) == 5
    green, orange, red = (color for _, color, _ in module.PING_LEVELS)

    def pings(row):
        return [(view.getText(), view._props["color"]) for view in (row.own, row.octogram)]
    assert pings(rows[2]) == [("you: 116 ms", orange), ("OctoGram: 131 ms", orange)], pings(rows[2])
    assert pings(rows[0]) == [("you: 14 ms", green), ("OctoGram: 38 ms", green)]
    assert pings(rows[1]) == [("you: no answer", red), ("OctoGram: no answer", red)]
    assert pings(rows[4]) == [("you: 163 ms", red), ("OctoGram: 176 ms", red)]
    assert rows[2].details.getText() == "Slow · last outage 3 d ago · last lag 1 min ago"
    copy = buttons.getChildAt(0)
    with extera_host._plugin_context(record.id):
        copy._click(copy)
    assert copied[-1].startswith("Telegram status: 1 down")
    assert len(record.instance.create_settings()) == 4


def test_order():
    def order(own):
        return module.Report(DATA, own).nearest()
    assert order({}) == [2, 4, 1, 3, 5]
    assert order({1: 116, 2: 16, 3: 111, 4: 15, 5: 166}) == [2, 4, 1, 3, 5], "a faster DC4 does not swap places"
    assert order({1: 200, 2: 180, 3: 201, 4: 181, 5: 20}) == [5, 2, 4, 1, 3]


def test_live():
    if "--live" not in sys.argv:
        return
    report = real_fetch(True)
    print(report.text(True, time.time()))
    assert len(report.centers) == 5 and sum(ping is not None for ping in report.own.values()) >= 4


failed = 0
for name, test in [(n, t) for n, t in list(globals().items()) if n.startswith("test_")]:
    try:
        test()
        print("ok  ", name)
    except Exception as e:
        failed += 1
        import traceback
        print("FAIL", name, type(e).__name__, e)
        traceback.print_exc(limit=-3)
extera_host._deactivate(record)
print("failed:", failed, "threads left:", [t.name for t in threading.enumerate() if t.name == "telegram-status"])
sys.exit(bool(failed))

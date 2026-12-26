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
open_chat = {"peer": -5, "topic": 77}
extera.current_topic = lambda: open_chat["topic"]
extera.current_peer = lambda: open_chat["peer"]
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


def send(text, reply=0, peer=-5):
    return extera_host._send_hook({"peer": peer, "text": text, "reply_to": reply})["strategy"]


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


def test_topic_only_for_the_open_chat():
    module.fetch = lambda own: module.Report(DATA, {})
    for peer, topic, expected in ((-6, 77, 0), (-5, 1, 0), (-5, 77, 77)):
        open_chat["topic"] = topic
        assert send("/status", peer=peer) == "cancel"
        wait_for(lambda: sent)
        target, _, _, reply = sent.pop()
        assert (target, reply) == (peer, expected), (target, reply, expected)


def test_failure_sends_nothing():
    def broken(own):
        raise module.requests.ConnectionError()
    # A changed format must fail like an unreachable server, not swallow the message or report all online.
    for fetch in (broken, lambda own: module.Report({"last_refresh": None, "status": []}, {}),
                  lambda own: module.Report({"last_refresh": NOW, "status": []}, {})):
        module.fetch = fetch
        del toasts[:]
        assert send("/status") == "cancel"
        wait_for(lambda: toasts)
        assert not sent and "nothing was sent" in toasts[-1]


def test_dropped_connection_is_retried():
    module.RETRY_SECONDS = 0
    calls = []
    real_get = module.requests.get

    def get(*args, **kwargs):
        calls.append(1)
        if len(calls) < 3:
            raise module.requests.ConnectionError("reset")
        return types.SimpleNamespace(raise_for_status=lambda: None, json=lambda: DATA)
    module.requests.get = get
    try:
        assert len(real_fetch(False).centers) == 5 and len(calls) == 3
        module.requests.get = lambda *args, **kwargs: (_ for _ in ()).throw(module.requests.ConnectionError("reset"))
        try:
            real_fetch(False)
            raise AssertionError("a lasting failure must surface")
        except module.requests.ConnectionError:
            pass
    finally:
        module.requests.get = real_get


def test_window():
    module.fetch = lambda own: module.Report(DATA, {1: 116, 2: 14, 3: 111, 4: None, 5: 163})
    shown = []
    real_show = module.AlertDialogBuilder.show
    module.AlertDialogBuilder.show = lambda dialog: shown.append(dialog) or real_show(dialog)
    [item] = extera_host._menu_list({"type": "DRAWER_MENU"})
    extera_host._menu_click({"id": item["id"], "context": {}})
    column = shown[0]._view
    summary, _, card, _, connection, buttons = [column.getChildAt(i) for i in range(column.getChildCount())]
    rows = [card.getChildAt(i) for i in range(card.getChildCount())]
    wait_for(lambda: summary._props["title"] == "1 down, 1 slow")
    assert connection._props["value"] == "Connected" and len(rows) == 5
    green, orange, red = (color for _, color, _ in module.PING_LEVELS)

    def pings(row):
        return [(view.getText(), view._props["color"]) for view in (row.own, row.octogram)]
    assert pings(rows[2]) == [("you 116 ms", orange), ("OctoGram 131 ms", orange)], pings(rows[2])
    assert pings(rows[0]) == [("you 14 ms", green), ("OctoGram 38 ms", green)]
    assert pings(rows[1]) == [("you no answer", red), ("OctoGram no answer", red)]
    assert pings(rows[4]) == [("you 163 ms", red), ("OctoGram 176 ms", red)]
    assert rows[2].details.getText() == "down 3 d ago · slow 1 min ago"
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

"""Installs the plugins into exDesktop's real plugin host with a fake client and a fake OBS.

Usage: <exDesktop>/python/python.exe -B tests/run.py <exDesktop>/python/extera <folder with websocket-client>
"""

import base64
import hashlib
import json
import socket
import struct
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, sys.argv[1])
sys.path.append(sys.argv[2])

PEERS = {42: {"type": "user", "bare_id": "42", "name": "Ada L_ove", "username": "ada",
              "phone": "491701234567", "about": "Math\n*Engines*", "premium": True},
         -5: {"type": "chat", "bare_id": "5", "name": "Small"},
         -1234567890: {"type": "channel", "bare_id": "1234567890", "name": "Big", "megagroup": True, "members": 12}}
copied, opened, alerts, logs = [], [], [], []
extera = types.ModuleType("_extera")



def peer_info(ident):
    # The real client makes up an empty person or channel for an id it has never seen (ResolveDialog in exd_plugins.cpp).
    unknown = {"type": "user" if ident > 0 else "channel", "bare_id": str(abs(ident)), "name": ""}
    return json.dumps(PEERS.get(ident, unknown if ident else {}))


extera.peer_info = peer_info
extera.copy = copied.append
extera.log = logs.append
extera.open_url = opened.append
extera.show_alert = lambda *args: alerts.append(args)
extera.sbx_owner = extera.sbx_push = extera.sbx_pop = None


def run_on_main(callback, *args):
    # The real client remembers the plugin that asked and runs the callback in its name.
    with extera_host._plugin_context(owner_of_thread()):
        callback()


def owner_of_thread():
    return extera_host.current_plugin_id() or {"user-utils": "user_utils"}.get(threading.current_thread().name, "dm_media_spoiler_exd")


extera.run_on_main = run_on_main
extera.__getattr__ = lambda name: (lambda *args: None)
sys.modules["_extera"] = extera

import extera_host  # noqa: E402
import plugin_guard  # noqa: E402

host_dir = Path(tempfile.mkdtemp())
extera_host._init({"plugins": str(host_dir / "plugins"), "settings": str(host_dir / "settings"), "lang": "en",
                   "client_version": "7.5.4.1", "unknown_sources": True, "sandbox_off": True})


def install(name):
    path = str(ROOT / (name + ".plugin"))
    findings = plugin_guard.scan(path)["findings"]
    assert not findings, findings
    info = extera_host._install({"path": path})
    record = extera_host._records[name]
    assert record.instance is not None and not info.get("error"), info
    return record


def click(kind, dialog, text=None):
    [item] = [i for i in extera_host._menu_list({"type": kind, "dialog_id": dialog}) if text in (None, i["text"])]
    extera_host._menu_click({"id": item["id"], "context": {"peer": dialog}})
    return item


def change_setting(plugin_id, key, value):
    # The settings window saves the value and then calls on_change.
    items = extera_host._settings_items(plugin_id)
    [index] = [i["index"] for i in items if i.get("key") == key]
    extera_host._setting_changed({"id": plugin_id, "index": index, "value": value})


class FakeObs(threading.Thread):
    """Just enough of obs-websocket 5, including the login check."""

    def __init__(self, password):
        super().__init__(daemon=True)
        self.password, self.streaming, self.recording = password, False, False
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        self.start()

    def run(self):
        while True:
            client, _ = self.listener.accept()
            try:
                self.serve(client)
            except (OSError, struct.error):
                pass
            client.close()

    @staticmethod
    def send(client, value):
        data = json.dumps(value).encode()
        assert len(data) < 65536
        client.sendall(b"\x81" + (bytes([len(data)]) if len(data) < 126 else b"\x7e" + struct.pack(">H", len(data))) + data)

    @staticmethod
    def receive(client):
        first, size = struct.unpack("BB", client.recv(2, socket.MSG_WAITALL))
        size &= 127
        if size == 126:
            [size] = struct.unpack(">H", client.recv(2, socket.MSG_WAITALL))
        mask = client.recv(4, socket.MSG_WAITALL)
        data = client.recv(size, socket.MSG_WAITALL) if size else b""
        if first & 15 == 8:
            raise OSError("closed")
        return json.loads(bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def serve(self, client):
        head = client.recv(4096).decode()
        key = next(line.split(": ")[1] for line in head.split("\r\n") if line.lower().startswith("sec-websocket-key"))
        accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        client.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        "Sec-WebSocket-Accept: %s\r\n\r\n" % accept).encode())
        self.send(client, {"op": 0, "d": {"rpcVersion": 1, "authentication": {"challenge": "c", "salt": "s"}}})
        secret = base64.b64encode(hashlib.sha256((self.password + "s").encode()).digest()).decode()
        want = base64.b64encode(hashlib.sha256((secret + "c").encode()).digest()).decode()
        if self.receive(client)["d"]["authentication"] != want:
            return
        self.send(client, {"op": 2, "d": {"negotiatedRpcVersion": 1}})
        while True:
            request = self.receive(client)["d"]["requestType"]
            active = self.streaming if request == "GetStreamStatus" else self.recording
            self.send(client, {"op": 7, "d": {"requestType": request, "responseData": {"outputActive": active}}})


def wait_for(condition):
    deadline = time.time() + 8
    while time.time() < deadline and not condition():
        time.sleep(0.05)
    return condition()


def test_user_utils():
    extera_host.set_setting("user_utils", "dc_tags", False)
    record = install("user_utils")
    click("PROFILE_ACTION_MENU", 42, "Copy Profile")
    print(copied[-1])
    assert copied[-1] == "\n".join((
        "Name: Ada L\\_ove", "Username: @ada", "Profile ID (client): `42`", "Profile ID (bot): `42`",
        "Account Age: " + sys.modules[record.id].account_age(42, None),
        "Link: https://t.me/ada", "Flags: Premium", "Bio:", "> Math",
        "> \\*Engines\\*"))
    extera_host.set_setting(record.id, "phone", True)
    click("PROFILE_ACTION_MENU", 42, "Copy Profile")
    assert "Phone: `+491701234567`" in copied[-1]
    click("PROFILE_ACTION_MENU", -1234567890, "Copy Profile")
    print(copied[-1])
    assert "(client): `1234567890`" in copied[-1] and "(bot): `-1001234567890`" in copied[-1] and "Members: 12" in copied[-1]
    assert "\nLink: https://t.me/c/1234567890/1" in copied[-1]
    click("PROFILE_ACTION_MENU", -5, "Copy Profile")
    assert "(bot): `-5`" in copied[-1]
    assert "Account Age" not in copied[-1], "groups have their own ids"
    assert len(record.instance.create_settings()) == 15
    extera_host._deactivate(record)


def test_account_age():
    extera_host.set_setting("user_utils", "dc_tags", False)
    first_log = len(logs)
    record = install("user_utils")
    module = sys.modules[record.id]
    month = module.estimated_month
    assert month(1) == (2013, 9) and month(1000000) == (2013, 9), "older than the table"
    assert month(9299605786) == month(99999999999) == (2026, 11), "newer than the table"
    assert month(400169472) == (2017, 7) and month(5000000000) == (2022, 3), month(5000000000)
    assert list(module.ID_DATES) == sorted(module.ID_DATES)
    now = module.time.localtime()
    age = module.account_age

    def told(year, month=now.tm_mon):
        return types.SimpleNamespace(registration_month="%02d.%d" % (month, year), phone_country="DE")
    assert age(1, told(now.tm_year)).startswith("less than a month (")
    assert age(1, told(now.tm_year - 1)).startswith("1 year (")
    assert age(1, told(now.tm_year - 3)).startswith("3 years (")
    assert age(1, told(now.tm_year + 1)).startswith("less than a month ("), "a wrong clock"
    estimate = age(400169472, None)
    assert estimate.startswith("~") and estimate.endswith(" years (July 2017)")
    for month_text in (None, "", "13.2017", "0.2017", "x"):
        assert age(400169472, types.SimpleNamespace(registration_month=month_text)) == estimate, month_text

    requests, timers = [], []
    module.send_request = lambda request, callback, account=None: requests.append((request, callback))
    module.run_on_ui_thread = lambda func, delay=0: timers.append(func) if delay else func()
    PEERS[400169472] = {"type": "user", "bare_id": "400169472", "name": "Old"}

    def copy_profile(answer):
        copied.clear()
        click("PROFILE_ACTION_MENU", 400169472, "Copy Profile")
        assert not copied, "waits for Telegram"
        request, callback = requests.pop()
        assert type(request).__name__ == "TL_messages_getPeerSettings", type(request)
        if answer:
            callback(*answer)
        timers.pop()()
        callback(None, None)
        assert len(copied) == 1, "copies once, whoever comes first"
        return copied[0].splitlines()
    lines = copy_profile((types.SimpleNamespace(settings=told(2017, 8)), None))
    assert lines == ["Name: Old", "Profile ID (client): `400169472`", "Profile ID (bot): `400169472`",
                     "Account Age: " + age(1, told(2017, 8)), "Phone Country: DE"], lines
    assert "~" not in lines[3] and lines[3].endswith("(August 2017)")
    for answer in ((types.SimpleNamespace(settings=types.SimpleNamespace()), None), None, (None, types.SimpleNamespace(text="PEER_ID_INVALID"))):
        assert copy_profile(answer)[3:] == ["Account Age: " + estimate]

    import exd_profile
    record.instance._peer_settings.clear()

    def rows(dialog):
        return exd_profile.rows(dialog, {"phone": "+49", "username": "@x", "bio": ""})
    assert rows(400169472) == [] and not requests, "opt-in"
    change_setting(record.id, "age_row", True)
    guess = [{"kind": "add", "text": estimate, "value": "Estimated account age"}]
    assert rows(400169472) == guess, rows(400169472)
    assert rows(400169472) == guess and len(requests) == 1, "asks once"
    assert rows(-1234567890) == [] and len(requests) == 1, "groups have their own ids"
    requests.pop()[1](types.SimpleNamespace(settings=told(2017, 8)), None)
    assert rows(400169472) == [{"kind": "add", "text": age(1, told(2017, 8)), "value": "Account age"}]
    failures = [line for line in logs[first_log:] if "failed" in line or "Traceback" in line]
    assert not failures, failures
    extera_host._deactivate(record)


def test_deep_links():
    copied.clear()
    first_log = len(logs)
    PEERS[-777] = {"type": "channel", "bare_id": "777", "name": "News", "username": "news"}
    PEERS[-888] = {"type": "channel", "bare_id": "888", "name": "Forum", "megagroup": True, "forum": True}
    PEERS[-889] = {"type": "channel", "bare_id": "889", "name": "Open forum", "username": "forum", "megagroup": True, "forum": True}
    PEERS[44] = {"type": "user", "bare_id": "44", "name": "Phone only", "phone": "4915"}
    messages, dialogs = {}, []
    extera.message_info = lambda dialog, ident: json.dumps(messages.get((dialog, ident), {}))
    record = install("deep_links")
    module = sys.modules[record.id]
    real_show = module.AlertDialogBuilder.show
    module.AlertDialogBuilder.show = lambda dialog: dialogs.append(dialog) or real_show(dialog)

    def message(dialog, ident, peer_type, **data):
        messages[dialog, ident] = {"id": ident, "dialog_id": dialog, "peer_type": peer_type, "sender_id": 42, **data}

    def offered():
        """What a click led to: every row of the list, clicked, or the link that was copied right away."""
        if not dialogs:
            return copied.pop() if copied else None
        dialog = dialogs.pop()
        assert not copied, "nothing is copied before the user picks a link"
        column = dialog._view
        rows = {}
        for row in [column.getChildAt(i) for i in range(column.getChildCount())]:
            with extera_host._plugin_context(record.id):
                row._click(row)
            rows[row._props["title"]] = copied.pop()
            if row._props["title"] != "Copy All":
                assert rows[row._props["title"]] == row._props["subtitle"], "a row shows the link it copies"
        assert list(rows)[-1] == "Copy All"
        assert rows.pop("Copy All").split("\n") == list(rows.values()), "every link in the order of the list"
        return dialog._title, rows

    def peer(dialog, kind="PROFILE_ACTION_MENU"):
        click(kind, dialog, "Copy Link…")
        return offered()

    def menu(dialog, ident):
        items = extera_host._menu_list({"type": "MESSAGE_CONTEXT_MENU", "dialog_id": dialog, "message_id": ident})
        if not items:
            return None
        [item] = items
        assert item["text"] == "Copy Link…"
        extera_host._menu_click({"id": item["id"], "context": {"peer": dialog, "message_id": ident}})
        found = offered()
        return found if isinstance(found, str) else found[1]
    ada = ("Copy link: Ada L_ove", {
        "Public link": "https://t.me/ada?profile", "Public deeplink": "tg://resolve?domain=ada&profile",
        "ID deeplink": "tg://openmessage?user_id=42",
        "Phone link": "https://t.me/+491701234567?profile", "Phone deeplink": "tg://resolve?phone=491701234567&profile"})
    assert peer(42) == ada and peer(42, "CHAT_ACTION_MENU") == ada
    assert list(peer(42)[1]) == list(ada[1]), "in this order"
    assert peer(44)[1] == {"ID deeplink": "tg://openmessage?user_id=44", "Phone link": "https://t.me/+4915?profile",
                           "Phone deeplink": "tg://resolve?phone=4915&profile"}
    assert peer(43) == "tg://openmessage?user_id=43", "a single link is copied right away"
    assert peer(-5) == "tg://chat?id=-5"
    assert peer(-1234567890) == ("Copy link: Big", {"ID link": "https://t.me/c/1234567890/1",
                                                    "ID deeplink": "tg://privatepost?channel=1234567890&post=1"})
    assert peer(-777)[1] == {"Public link": "https://t.me/news", "Public deeplink": "tg://resolve?domain=news",
                             "ID link": "https://t.me/c/777/1", "ID deeplink": "tg://privatepost?channel=777&post=1"}

    message(-888, 16, "channel", topic_id=4)
    assert menu(-888, 16) == {"Sender deeplink": "tg://openmessage?user_id=42", "Topic link": "https://t.me/c/888/4",
                              "Topic deeplink": "tg://privatepost?channel=888&post=4"}
    message(-889, 16, "channel", topic_id=4, out=True)
    assert menu(-889, 16) == {"Topic link": "https://t.me/forum/4", "Topic deeplink": "tg://resolve?domain=forum&post=4",
                              "Message ID link": "https://t.me/c/889/16", "Message ID deeplink": "tg://privatepost?channel=889&post=16"}
    message(-1234567890, 17, "channel", topic_id=1)
    assert menu(-1234567890, 17) == "tg://openmessage?user_id=42", "groups without topics report topic 1"
    message(-1234567890, 10, "channel", out=True)
    assert menu(-1234567890, 10) is None, "no entry without a link"
    message(-5, 11, "chat", fwd_from_id=-777, fwd_msg_id=30, sender_id=-1234567890)
    assert menu(-5, 11) == {"Original link": "https://t.me/news/30", "Original deeplink": "tg://resolve?domain=news&post=30",
                            "Sender link": "https://t.me/c/1234567890/1",
                            "Sender deeplink": "tg://privatepost?channel=1234567890&post=1"}
    message(42, 12, "user", fwd_from_id=-1234567890, fwd_msg_id=31)
    assert menu(42, 12) == {"Original link": "https://t.me/c/1234567890/31",
                            "Original deeplink": "tg://privatepost?channel=1234567890&post=31"}
    message(42, 13, "user", fwd_from_id=43)
    assert menu(42, 13) == "tg://openmessage?user_id=43"
    message(42, 14, "user", fwd_date=1700000000)
    assert menu(42, 14) is None, "the source is hidden"
    message(-777, 15, "channel", post=True, sender_id=-777)
    assert menu(-777, 15) == {"Message ID link": "https://t.me/c/777/15", "Message ID deeplink": "tg://privatepost?channel=777&post=15"}

    message(-1234567890, 18, "channel", sender_id=-1234567890)
    assert menu(-1234567890, 18) is None, "an anonymous admin has no link"
    message(-1234567890, 19, "channel", sender_id=-777)
    assert menu(-1234567890, 19) == {"Sender link": "https://t.me/news", "Sender deeplink": "tg://resolve?domain=news"}
    PEERS[45] = {"type": "user", "bare_id": "45", "name": "", "phone": "4916"}
    assert peer(45)[0] == "Copy link", "no name, no colon"
    toasts = []
    real_toast = extera.toast_show
    extera.toast_show = lambda *args: toasts.append(args)
    [item] = extera_host._menu_list({"type": "MESSAGE_CONTEXT_MENU", "dialog_id": -1234567890, "message_id": 17})
    change_setting(record.id, "sender", False)
    extera_host._menu_click({"id": item["id"], "context": {"peer": -1234567890, "message_id": 17}})
    assert offered() is None and len(toasts) == 1, "links can vanish while the menu is open"
    extera.toast_show = real_toast
    change_setting(record.id, "sender", True)

    change_setting(record.id, "deeplinks", False)
    assert menu(-777, 15) == "https://t.me/c/777/15"
    assert peer(42)[1] == {"Public link": "https://t.me/ada?profile", "ID deeplink": "tg://openmessage?user_id=42",
                           "Phone link": "https://t.me/+491701234567?profile"}, "a link that only exists as deeplink stays"
    change_setting(record.id, "deeplinks", True)
    change_setting(record.id, "link_app", 1)
    assert menu(-1234567890, 17) == "tg://user?id=42"
    for key in ("public", "phone"):
        change_setting(record.id, key, False)
    assert peer(42) == "tg://user?id=42"
    change_setting(record.id, "profile", False)
    assert peer(42) is None, "every kind is switched off"
    change_setting(record.id, "sender", False)
    assert menu(-1234567890, 17) is None

    def follow(host, **query):
        opened.clear()
        handled = extera_host._event({"type": "intent", "before": True, "context": {
            "url": "tg://" + host, "scheme": "tg", "host": host, "path": "", "query_args": query}})
        return handled, list(opened)
    assert follow("user", id="42") == (True, ["tg://resolve?domain=ada&profile"])
    assert follow("openmessage", user_id="42") == (True, ["tg://resolve?domain=ada"])
    assert follow("user", id="44") == (True, ["tg://resolve?phone=4915&profile"])
    assert follow("user", id="43") == (True, []), "nobody to open without a username"
    assert follow("user", id="x") == (False, []) and follow("openmessage", chat_id="5") == (False, [])
    logged = len(logs)
    assert follow("user", id="²") == (False, []) and logs[logged:] == [], "not every digit is a number: %s" % logs[logged:]
    assert follow("user", id="42", name="x") == (True, ["tg://resolve?domain=ada&profile"]), "other parameters change nothing"
    assert follow("USER", id="42") == (True, ["tg://resolve?domain=ada&profile"])
    assert follow("resolve", domain="ada") == (False, []), "other links stay untouched"
    change_setting(record.id, "open_links", False)
    assert follow("user", id="42") == (False, [])

    change_setting(record.id, "in_profiles", False)
    assert not extera_host._menu_list({"type": "PROFILE_ACTION_MENU"}) and extera_host._menu_list({"type": "CHAT_ACTION_MENU"})
    change_setting(record.id, "chat", False)
    assert not extera_host._menu_list({"type": "CHAT_ACTION_MENU"})
    change_setting(record.id, "in_messages", False)
    assert menu(-777, 15) is None
    failures = [line for line in logs[first_log:] if "failed" in line]
    assert not failures, "the host only logs what goes wrong in a hook: %s" % failures
    module.AlertDialogBuilder.show = real_show
    extera_host._deactivate(record)

def test_datacenter_tags():
    import tl_runtime
    commands, asked = [], []

    def ui_command(raw):
        commands.append(json.loads(raw))
        return "{}"
    extera.ui_command = ui_command
    extera_host.set_setting("user_utils", "dc_tags", True)
    PEERS.update({50: {"type": "user", "bare_id": "50", "access_hash": "9", "name": "Hash"},
                  51: {"type": "user", "bare_id": "51", "name": "Min"},
                  52: {"type": "user", "bare_id": "52", "access_hash": "9", "name": "No photo"}})
    record = install("user_utils")
    module, plugin = sys.modules[record.id], record.instance
    module.LOOKUP_DELAY = 0.1
    tl = module.TLRPC
    photos = {50: 4, 51: 5}

    def send(request, callback, account=None):
        assert tl_runtime.serialize(request)
        ids = [person.user_id for person in request.id]
        asked.append((type(request.id[0]).__name__, ids))
        callback(tl_runtime.Vector([tl.TL_user(id=i, photo=tl.TL_userProfilePhoto(photo_id=1, dc_id=photos[i]) if i in photos else None)
                  for i in ids]), None)
    module.send_request = send
    token = next(c["token"] for c in commands if c["op"] == "part" and c["part"] == "message.tag")

    def tag(user, text=""):
        return extera_host._event({"type": "widget_part", "token": token, "part": "message.tag", "text": text,
                                   "dialog_id": -1234567890, "message_id": 7, "user_id": user})
    assert tag(50) == {} and tag(51) == {} and tag(52) == {} and tag(-1234567890) == {}
    assert wait_for(lambda: any(c["op"] == "update" and c["token"] == token for c in commands)), commands
    assert asked == [("TL_inputUser", [50, 52]), ("TL_inputUserFromMessage", [51])], asked
    assert tag(50) == {"text": "DC4 AMS", "color": "#65AADD"}, tag(50)
    assert tag(51, "admin") == {"text": "admin · DC5 SIN"}, tag(51, "admin")
    assert tag(52) == {}
    time.sleep(0.4)
    assert len(asked) == 2, "nobody is asked about twice"
    extera_host.set_setting(record.id, "dc_style", 1)
    assert tag(50)["text"] == "DC4"
    extera_host.set_setting(record.id, "dc_style", 0)
    with extera_host._plugin_context(record.id):
        plugin._apply_datacenters(False)
    assert commands[-1]["op"] == "update" and tag(50) == {}
    extera_host.set_setting(record.id, "dc_tags", True)
    extera_host._deactivate(record)
    record = install("user_utils")
    assert record.instance._datacenters.known == {50: 4, 51: 5}, "remembered after a restart"
    extera_host._deactivate(record)
    time.sleep(2)
    assert not [t for t in threading.enumerate() if t.name == "user-utils"]


def test_datacenter_lookups_recover():
    import tl_runtime
    extera.ui_command = lambda raw: "{}"
    extera_host.set_setting("user_utils", "dc_tags", True)
    PEERS.update({ident: {"type": "user", "bare_id": str(ident), "access_hash": "9", "name": "Later"} for ident in (70, 71)})
    record = install("user_utils")
    module, centers = sys.modules[record.id], record.instance._datacenters
    module.LOOKUP_DELAY = 0.1
    tl = module.TLRPC
    answers, asked = [tl_runtime.TL_error(420, "FLOOD_WAIT_1")], []

    def send(request, callback, account=None):
        ids = [person.user_id for person in request.id]
        asked.append(ids)
        if answers:
            callback(None, answers.pop())
        else:
            callback(tl_runtime.Vector([tl.TL_user(id=i, photo=tl.TL_userProfilePhoto(photo_id=1, dc_id=2)) for i in ids]), None)
    module.send_request = send
    centers.get(70, -1234567890, 7)
    assert wait_for(lambda: centers.known.get(70) == 2), "asked again after the wait Telegram demanded"
    assert asked == [[70], [70]], asked

    module.MAX_REMEMBERED = 2
    centers.known = {1: 1, 2: 2, 3: 3}
    centers.get(71, -1234567890, 7)
    assert wait_for(lambda: centers.known == {71: 2}), centers.known
    assert centers.get(70, -1234567890, 7) is None
    assert wait_for(lambda: centers.known.get(70) == 2), "forgotten people are asked about again"
    centers.asked = {1, 2}
    centers.get(3, -1234567890, 7)
    assert centers.asked == {3}, "the list of people asked about does not grow forever"
    extera_host._deactivate(record)


def test_datacenter_lookups_without_answer():
    extera.ui_command = lambda raw: "{}"
    extera_host.set_setting("user_utils", "dc_tags", True)
    PEERS.update({ident: {"type": "user", "bare_id": str(ident), "access_hash": "9", "name": "Silent"} for ident in (80, 81)})
    asked = []

    def start(timeout):
        record = install("user_utils")
        module = sys.modules[record.id]
        module.LOOKUP_DELAY, module.ANSWER_TIMEOUT = 0.1, timeout
        module.send_request = lambda request, callback, account=None: asked.append([person.user_id for person in request.id])
        return record, record.instance._datacenters
    record, centers = start(30)
    centers.get(80, -1234567890, 7)
    assert wait_for(lambda: asked == [[80]]), asked
    extera_host._deactivate(record)
    time.sleep(0.5)
    assert not [t for t in threading.enumerate() if t.name == "user-utils"], "unloading does not wait for Telegram"

    record, centers = start(0.3)
    centers.get(81, -1234567890, 7)
    assert wait_for(lambda: asked == [[80], [81]] and 81 not in centers.asked), "asked again later, because an answer after the wait is lost"
    extera_host._deactivate(record)


def test_labels_and_account_tags():
    extera_host.set_setting("user_utils", "dc_tags", False)
    commands = []
    extera.ui_command = lambda raw: commands.append(json.loads(raw)) or "{}"
    PEERS[60] = {"type": "user", "bare_id": "60", "name": "Eve", "bot": True, "contact": True, "premium": True}
    PEERS[61] = {"type": "user", "bare_id": "61", "name": "Mallory", "scam": True}
    record = install("user_utils")
    module, plugin = sys.modules[record.id], record.instance
    token = next(c["token"] for c in commands if c["op"] == "part")

    def tag(user, text=""):
        return extera_host._event({"type": "widget_part", "token": token, "part": "message.tag", "text": text,
                                   "dialog_id": -1234567890, "message_id": 7, "user_id": user})
    assert tag(60) == {"text": "bot · contact"}, tag(60)
    assert tag(61, "admin") == {"text": "admin · scam", "color": "#E05A5A"}, tag(61, "admin")
    change_setting(record.id, "tag_premium", True)
    change_setting(record.id, "tag_bot", False)
    assert tag(60)["text"] == "contact · premium"
    asked = []
    extera.peer_info = lambda ident: asked.append(ident) or peer_info(ident)
    with extera_host._plugin_context(record.id):
        plugin._refresh_tags()
    assert [tag(60)["text"] for _ in range(20)] == ["contact · premium"] * 20 and asked == [60], "one lookup for many messages"
    with extera_host._plugin_context(record.id):
        plugin._redraw_tags()
    assert tag(60) and asked == [60], "new datacenters do not look everybody up again"
    module.TAG_LIFETIME = 0
    with extera_host._plugin_context(record.id):
        plugin._refresh_tags()
    PEERS[60]["contact"] = False
    assert tag(60)["text"] == "premium"
    PEERS[60]["contact"] = True
    assert tag(60)["text"] == "contact · premium", "a changed account type is noticed after a while"
    module.MAX_TAGGED = 2
    for user in range(100, 110):
        tag(user)
    assert len(plugin._tagged) <= 2, "does not grow forever"
    extera.peer_info = peer_info

    dialogs = []
    real_show = module.AlertDialogBuilder.show
    module.AlertDialogBuilder.show = lambda dialog: dialogs.append(dialog) or real_show(dialog)

    def items():
        return [dialogs[-1]._view.getChildAt(i) for i in range(dialogs[-1]._view.getChildCount())]
    click("PROFILE_ACTION_MENU", 60, "Set Label…")
    field, chips, buttons = items()
    assert dialogs[-1]._title == "Label for Eve"
    field.text = "  scammer "
    chips._picked(4)
    with extera_host._plugin_context(record.id):
        [save] = [buttons.getChildAt(i) for i in range(buttons.getChildCount())]
        save._click(save)
    assert commands[-1]["op"] == "update", "the tags refresh right away"
    assert tag(60) == {"text": "scammer · contact · premium", "color": "#A695E7"}, tag(60)
    click("PROFILE_ACTION_MENU", 60, "Set Label…")
    field, chips, buttons = items()
    assert field.text == "scammer" and chips.selected == 4 and buttons.getChildCount() == 2
    with extera_host._plugin_context(record.id):
        remove = buttons.getChildAt(0)
        remove._click(remove)
    assert tag(60) == {"text": "contact · premium"}
    count = len(dialogs)
    click("PROFILE_ACTION_MENU", -5, "Set Label…")
    assert len(dialogs) == count, "groups have no label"
    module.AlertDialogBuilder.show = real_show
    extera_host._deactivate(record)


def test_updater():
    record = install("exd_updater")
    click("DRAWER_MENU", 0)
    assert opened == ["tg://exd_update"], opened
    extera_host._deactivate(record)


def test_spoiler():
    obs = FakeObs("right")
    extera_host.set_setting("dm_media_spoiler_exd", "obs_url", "ws://127.0.0.1:%d" % obs.port)
    extera_host.set_setting("dm_media_spoiler_exd", "obs_password", "wrong")
    record = install("dm_media_spoiler_exd")
    module = sys.modules[record.id]
    module.POLL_SECONDS = module.RETRY_SECONDS = 0.1
    plugin = record.instance
    assert wait_for(lambda: "password" in plugin._note), plugin._note
    record_note = plugin._note
    extera_host._deactivate(record)
    time.sleep(0.3)

    extera_host.set_setting("dm_media_spoiler_exd", "obs_password", "right")
    record = install("dm_media_spoiler_exd")
    plugin = record.instance
    module = sys.modules[record.id]
    module.POLL_SECONDS = module.RETRY_SECONDS = 0.1
    reminders = []
    plugin._remind = lambda: reminders.append(1)
    assert wait_for(lambda: plugin._note == "Connected to OBS."), (record_note, plugin._note)
    time.sleep(2.3)
    obs.recording = True
    time.sleep(0.5)
    assert not reminders, "recordings are off by default"
    obs.streaming = True
    assert wait_for(lambda: reminders)
    time.sleep(0.5)
    assert len(reminders) == 1, "one reminder per stream"
    obs.streaming = False
    assert wait_for(lambda: not plugin._active["obs"])
    obs.streaming = True
    assert wait_for(lambda: len(reminders) == 2)
    assert len(plugin.create_settings()) == 9
    type(plugin)._remind(plugin)
    extera_host.set_setting(record.id, "obs_url", "ws://127.0.0.1:1")
    assert wait_for(lambda: "cannot be reached" in plugin._note), "a new address is used without a restart: " + plugin._note
    extera_host._deactivate(record)
    time.sleep(3)
    assert not [t for t in threading.enumerate() if t.name == "dm-media-spoiler"]
    assert alerts and "Streamer Mode" in str(alerts[-1]) and "A stream or recording started" in str(alerts[-1]), alerts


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
print("failed:", failed)
sys.exit(bool(failed))

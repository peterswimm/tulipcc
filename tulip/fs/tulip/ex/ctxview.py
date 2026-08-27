# ctxview -- show what the desk is currently mapped to.
#
# A desktop mapping bridge changes what control surfaces do as application focus
# changes. This listens for the JSON lines such a bridge emits and displays the
# active context, so the surface's current meaning is readable at a glance
# instead of being guessed from muscle memory.
#
# It also understands the transport lines LinkContext prints, so tempo and
# playing state land on the same screen.
#
#   run('ctxview')
#
# Feed it from anything that can send UDP, one JSON object per datagram or per
# line:
#
#   {"type": "context",   "id": 1, "name": "ableton/session", "page": 1}
#   {"type": "transport", "playing": true, "tempo": 120.0, "peers": 1}
#
#   LinkContext | socat - UDP-DATAGRAM:tulip.local:9009

import json
import socket

import tulip

PORT = 9009

app = None
sock = None
labels = {}

context = {"name": "waiting for a bridge", "id": 0, "page": None}
transport = {"playing": None, "tempo": None, "peers": None}
last_seen = None


def open_socket():
    global sock
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setblocking(False)
    sock.bind(("0.0.0.0", PORT))


def close_socket():
    global sock
    if sock is not None:
        sock.close()
        sock = None


def apply_message(message):
    global last_seen
    kind = message.get("type")

    if kind == "context":
        context["name"] = message.get("name", "?")
        context["id"] = message.get("id", 0)
        context["page"] = message.get("page")
    elif kind == "transport":
        transport["playing"] = message.get("playing")
        transport["tempo"] = message.get("tempo")
        transport["peers"] = message.get("peers")
    else:
        return False

    last_seen = tulip.ticks_ms()
    return True


def read_socket():
    # One datagram may hold several lines, and a sender that goes away must not
    # take the display with it.
    changed = False
    while True:
        try:
            data = sock.recv(1024)
        except OSError:
            break
        if not data:
            break
        for line in data.decode().split("\n"):
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if isinstance(message, dict) and apply_message(message):
                changed = True
    return changed


def transport_text():
    if transport["playing"] is None:
        return "transport: no link session"
    state = "playing" if transport["playing"] else "stopped"
    tempo = "?" if transport["tempo"] is None else "%.1f" % transport["tempo"]
    peers = "?" if transport["peers"] is None else transport["peers"]
    return "%s   %s bpm   %s peer(s)" % (state, tempo, peers)


def age_text():
    if last_seen is None:
        return "listening on udp %d" % PORT
    seconds = (tulip.ticks_ms() - last_seen) // 1000
    if seconds < 2:
        return "updated just now"
    return "updated %ds ago" % seconds


def redraw():
    page = context["page"]
    labels["name"].label.set_text(context["name"])
    labels["id"].label.set_text(
        "context %d%s" % (context["id"], "" if page is None else "   page %d" % (page + 1))
    )
    labels["transport"].label.set_text(transport_text())
    labels["age"].label.set_text(age_text())


def frame(x):
    # Redraw on new data, and once a second anyway so the age stays honest.
    if read_socket() or (tulip.ticks_ms() % 1000) < 20:
        redraw()


def activate_callback(screen):
    open_socket()
    tulip.frame_callback(frame)


def deactivate_callback(screen):
    tulip.frame_callback()
    close_socket()


def run(screen):
    global app
    app = screen
    screen.bg_color = 0

    labels["name"] = tulip.UILabel(context["name"], fg_color=255, w=900)
    labels["id"] = tulip.UILabel("", fg_color=190, w=900)
    labels["transport"] = tulip.UILabel("", fg_color=140, w=900)
    labels["age"] = tulip.UILabel("", fg_color=100, w=900)

    screen.add(labels["name"], x=60, y=200)
    screen.add(labels["id"], x=60, y=260)
    screen.add(labels["transport"], x=60, y=320)
    screen.add(labels["age"], x=60, y=380)

    screen.activate_callback = activate_callback
    screen.deactivate_callback = deactivate_callback
    screen.present()
    redraw()

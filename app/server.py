#!/usr/bin/env python3
"""Party quiz server. Only needs Python 3.8+, nothing to install.

Views:  /host (this Mac only)   /tv (this Mac only)   / (guests' phones)
Saved game: ../data/game.json   Music and pictures: ../media
"""
import copy, csv, io, json, mimetypes, os, re, secrets, shutil, socket, subprocess
import sys, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, unquote
import urllib.request

APP = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(APP)
MEDIA = os.path.join(ROOT, "media")
DATA = os.path.join(ROOT, "data")
SAVE = os.environ.get("QUIZ_SAVE") or os.path.join(DATA, "game.json")
SAMPLE = os.path.join(ROOT, "questions.csv")
COLORS = ["#ff7a6b", "#ffc93c", "#2fd1ae", "#a78bfa", "#4cb8ff", "#ff8fcb", "#b6e04b", "#ff9f45"]
AUDIO = (".mp3", ".m4a", ".wav", ".aac", ".ogg", ".flac")
IMAGE = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic")
THEMES = {"christmas": "Christmas quiz", "meadow": "Quiz night", "classic": "Quiz night"}     # name -> default title
IS_MAC = sys.platform == "darwin"

lock = threading.RLock()
changed = threading.Condition(lock)
version = 0
undo_stack = []
phones = {}      # token -> {"team": id, "streams": n, "seen": time}
notice = {"id": 0, "text": ""}
addresses = []
port = 8080


class Oops(Exception):
    """A message that is safe to show to the host or a guest."""


def new_id():
    return secrets.token_hex(4)


def fresh_game():
    return {"teams": [], "questions": [], "used": {}, "screen": "lobby", "current": None,
            "settings": {"timer": 15, "title": "", "theme": "christmas"}}


G = fresh_game()


# ---------- saving ----------
def save():
    os.makedirs(os.path.dirname(SAVE), exist_ok=True)
    tmp = SAVE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"game": G, "phones": {t: p["team"] for t, p in phones.items()}}, f,
                  ensure_ascii=False, indent=1)
    os.replace(tmp, SAVE)


def load():
    global G
    if os.path.exists(SAVE):
        try:
            with open(SAVE, encoding="utf-8") as f:
                d = json.load(f)
            base = fresh_game()
            base.update(d["game"])
            if "theme" not in base["settings"] and base["settings"].get("title") == "Quiz night":
                base["settings"]["title"] = ""       # never renamed: let the theme choose the title
            base["settings"] = {**fresh_game()["settings"], **base["settings"]}
            if base["settings"]["theme"] not in THEMES:
                base["settings"]["theme"] = "christmas"
            G = base
            for t, team in d.get("phones", {}).items():
                phones[t] = {"team": team, "streams": 0, "seen": 0}
            c = G["current"]
            if c and c.get("deadline"):          # a restart shouldn't eat the team's time
                start_timer(c)
            return
        except Exception as e:
            broken = SAVE + ".unreadable-" + time.strftime("%Y%m%d-%H%M%S")
            shutil.copy(SAVE, broken)
            print("The saved game could not be read (%s). A copy is kept at %s" % (e, broken))
    if os.path.exists(SAMPLE):
        with open(SAMPLE, "rb") as f:
            G["questions"] = parse_questions(f.read())[0]


def bump(persist=True):
    global version
    version += 1
    if persist:
        try:
            save()
        except OSError as e:
            say("Autosave failed: %s" % e)
    changed.notify_all()


def say(text):
    notice["id"] += 1
    notice["text"] = text


# ---------- questions file ----------
ALIASES = {"category": "category", "topic": "category", "theme": "category",
           "points": "points", "price": "points", "value": "points", "score": "points",
           "question": "question", "answer": "answer", "media": "media", "music": "media",
           "file": "media", "image": "media", "spotify": "media", "start": "start", "start_seconds": "start"}


def decode(raw):
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16")
    for enc in ("utf-8-sig", "cp1250"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    raise Oops("I can't read this file's text. Save it as CSV UTF-8 and try again.")


def clean_question(r):
    def num(v, name, default=None):
        v = str(v if v is not None else "").strip().replace(",", ".")
        if not v and default is not None:
            return default
        try:
            n = float(v)
            if n < 0 or n != n or n > 1e6:
                raise ValueError
            return int(n) if n == int(n) else n
        except ValueError:
            raise Oops("%s must be a number (got \u201c%s\u201d)" % (name, v))
    q = {k: str(r.get(k) or "").strip() for k in ("category", "question", "answer", "media")}
    q["points"] = num(r.get("points"), "points")
    q["start"] = num(r.get("start"), "start", 0)
    for k in ("category", "question"):
        if not q[k]:
            raise Oops("%s is empty" % k)
    return q


def parse_questions(raw):
    text = decode(raw).strip()
    if not text:
        raise Oops("The file is empty.")
    if text[0] in "[{":
        try:
            rows = json.loads(text)
        except ValueError as e:
            raise Oops("The JSON has a mistake: %s" % e)
        if isinstance(rows, dict):
            rows = rows.get("questions")
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise Oops("The JSON should be a list of questions.")
        first = 1
    else:
        head = text.splitlines()[0]
        delim = max(",;\t", key=head.count)
        rows = list(csv.DictReader(io.StringIO(text), delimiter=delim))
        first = 2
    good, bad = [], []
    for i, r in enumerate(rows):
        n = {}
        for k, v in r.items():
            key = ALIASES.get(str(k or "").strip().lower().replace(" ", "_"))
            if key:
                n[key] = v
        if i == 0 and not {"category", "points", "question"} <= set(n):
            raise Oops("The file needs the columns category, points, question and answer.")
        if not any(str(v or "").strip() for v in n.values()):
            continue
        try:
            q = clean_question(n)
            q["id"] = new_id()
            good.append(q)
        except Oops as e:
            bad.append("%s %d: %s" % ("Row" if first == 2 else "Item", i + first, e))
    return good, bad


def to_csv():
    out = io.StringIO()
    w = csv.writer(out)
    cols = ["category", "points", "question", "answer", "media", "start"]
    w.writerow(cols)
    for q in G["questions"]:
        w.writerow([q[c] if not (c == "start" and not q[c]) else "" for c in cols])
    return ("\ufeff" + out.getvalue()).encode("utf-8")


def spotify_uri(s):
    m = re.search(r"(?:open\.spotify\.com/(?:intl-[a-z-]+/)?track/|spotify:track:)([A-Za-z0-9]{22})", s)
    return "spotify:track:" + m.group(1) if m else None


def media_info(q):
    m = q["media"]
    if not m:
        return None
    if spotify_uri(m):
        return {"kind": "spotify"}
    if "spotify" in m.lower():
        return {"kind": "missing", "why": "This Spotify link isn't a link to a song"}
    name = os.path.basename(m)
    ext = os.path.splitext(name)[1].lower()
    if not os.path.isfile(os.path.join(MEDIA, name)):
        return {"kind": "missing", "why": "\u201c%s\u201d isn't in the media folder" % name}
    if ext in AUDIO:
        return {"kind": "audio", "file": name}
    if ext in IMAGE:
        return {"kind": "image", "file": name}
    return {"kind": "missing", "why": "This type of file isn't supported"}


# ---------- Spotify (through the Spotify app on this Mac) ----------
spotify_jobs = threading.Lock()


def spotify(cmd, uri=None, start=0):
    if cmd == "play":
        lines = ['play track "%s"' % uri]
        if start:
            lines += ["delay 0.4", "set player position to %s" % int(start)]
    else:
        lines = [{"pause": "pause", "resume": "play"}[cmd]]
    script = 'tell application "Spotify"\n%s\nend tell' % "\n".join(lines)

    def run():
        with spotify_jobs:
            err = ""
            if not IS_MAC:
                err = "Spotify control only works on a Mac."
            else:
                try:
                    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=25)
                    if r.returncode:
                        e = r.stderr
                        err = ("Allow Terminal to control Spotify: System Settings \u2192 Privacy & Security \u2192 Automation."
                               if "-1743" in e else "Spotify didn't respond. Is the Spotify app installed and signed in? " + e.strip()[-160:])
                except Exception as e:
                    err = "Spotify didn't respond: %s" % e
            if err and cmd != "pause":
                with lock:
                    say(err)
                    c = G["current"]
                    if c:
                        c["playing"] = False
                    bump(False)
    threading.Thread(target=run, daemon=True).start()


def stop_music(c):
    """Pause whatever plays. File playback is paused by the host page when it sees playing=False."""
    if c and c.get("playing"):
        c["playing"] = False
        q = question(c["qid"])
        if q and spotify_uri(q["media"]):
            spotify("pause")


# ---------- game rules ----------
def question(qid):
    return next((q for q in G["questions"] if q["id"] == qid), None)


def team(tid):
    return next((t for t in G["teams"] if t["id"] == tid), None)


def active(c):
    """The team whose turn it is: the first in the queue that hasn't been marked wrong."""
    return next((e["team"] for e in c["queue"] if e["team"] not in c["out"]), None) if c else None


def start_timer(c):
    c["deadline"] = time.time() + G["settings"]["timer"]


def scores():
    s = {t["id"]: t.get("adjust", 0) for t in G["teams"]}
    for qid, u in G["used"].items():
        for t, p in split_of(u).items():
            if t in s:
                s[t] += p
    return {t: neat(p) for t, p in s.items()}


def neat(v):
    return int(v) if v == int(v) else round(v, 1)


def equal_split(points, teams):
    """Same amount for everyone, never more than the question is worth. 100 for 3 teams is 33 each."""
    if not teams:
        return {}
    v = points / len(teams)
    return {t: neat(v if v * 2 == int(v * 2) else int(v)) for t in teams}


def split_of(u):
    """Who got how much for a question. Games saved by the first version only stored the winners."""
    return u["split"] if "split" in u else equal_split(u["points"], u["winners"])


def set_split(u, split):
    u["split"] = {t: neat(p) for t, p in split.items() if p > 0}
    u["winners"] = list(u["split"])


def buzz(token, round_id):
    with lock:
        p = phones.get(token)
        tid = p and p["team"]
        if not tid or not team(tid):
            raise Oops("Join a team first.")
        c = G["current"]
        if (not c or G["screen"] != "question" or not c["open"] or c["round"] != round_id
                or tid in c["out"] or any(e["team"] == tid for e in c["queue"])):
            return
        c["queue"].append({"team": tid, "at": time.time()})
        if active(c) == tid:
            start_timer(c)
            stop_music(c)
        bump()


def need_question():
    c = G["current"]
    if not c or not question(c["qid"]):
        raise Oops("Open a question first.")
    return c


def new_round(c, is_open):
    c.update(open=is_open, queue=[], out=[], deadline=None, round=new_id())


def host(a, d):
    """Every host button ends up here. Returns an optional reply."""
    global G
    reply = {}
    no_undo = {"undo", "media", "release", "open", "timer"}
    before = copy.deepcopy(G)
    c = G["current"]

    if a == "undo":
        if not undo_stack:
            raise Oops("Nothing to undo.")
        now, G = G, undo_stack.pop()
        n, o = G["current"], now["current"]
        if n:
            n["playing"] = False
            if o and o["round"] == n["round"]:     # keep taps that arrived in the meantime
                have = {e["team"] for e in n["queue"]}
                n["queue"] += [e for e in o["queue"] if e["team"] not in have]
            if active(n) and G["screen"] == "question":
                start_timer(n)
        stop_music(o)

    # --- moving between screens
    elif a == "screen":
        if d["screen"] not in ("lobby", "board", "results"):
            raise Oops("Unknown screen.")
        stop_music(c)
        G["screen"], G["current"] = d["screen"], None
    elif a == "pick":
        if not question(d["id"]):
            raise Oops("That question no longer exists.")
        stop_music(c)
        G["current"] = {"qid": d["id"], "playing": False, "n": 1}
        new_round(G["current"], False)
        G["screen"] = "answer" if d["id"] in G["used"] else "question"

    # --- during a question
    elif a == "open":
        c = need_question()
        if G["screen"] != "question":
            raise Oops("This question is already answered.")
        c["open"] = bool(d.get("open", True))
    elif a == "wrong":
        c = need_question()
        t = active(c)
        if not t or (d.get("team") and d["team"] != t):
            raise Oops("No team is answering right now.")
        c["out"].append(t)
        c["deadline"] = None
        if active(c):
            start_timer(c)
    elif a == "correct":
        c = need_question()
        t = active(c)
        if not t or (d.get("team") and d["team"] != t):
            raise Oops("No team is answering right now.")
        finish(c, [t])
    elif a == "reveal":
        finish(need_question(), [])
    elif a == "winners":
        c = need_question()
        if c["qid"] not in G["used"]:
            raise Oops("Show the answer first.")
        u = G["used"][c["qid"]]
        set_split(u, equal_split(u["points"], [t["id"] for t in G["teams"] if t["id"] in d["teams"]]))
    elif a == "split":           # one team's part, limited to what the other teams left over
        c = need_question()
        if c["qid"] not in G["used"]:
            raise Oops("Show the answer first.")
        if not team(d["id"]):
            raise Oops("That team no longer exists.")
        try:
            want = float(str(d["to"]).strip().replace(",", ".") or 0)
            if want != want:
                raise ValueError
        except ValueError:
            raise Oops("Type a number of points.")
        u = G["used"][c["qid"]]
        new = dict(split_of(u))
        new.pop(d["id"], None)
        free = u["points"] - sum(new.values())
        new[d["id"]] = max(0, min(want, free))
        set_split(u, {t["id"]: new[t["id"]] for t in G["teams"] if t["id"] in new})
        reply = {"limited": want > free, "free": neat(free)}
    elif a == "reset":
        c = need_question()
        G["used"].pop(c["qid"], None)
        G["screen"] = "question"
        c["n"] = c.get("n", 1) + 1
        new_round(c, True)
    elif a == "timer":
        c = need_question()
        if active(c):
            start_timer(c)
    elif a == "media":
        c = need_question()
        q = question(c["qid"])
        info = media_info(q) or {}
        if info.get("kind") == "missing":
            raise Oops(info["why"])
        if info.get("kind") not in ("audio", "spotify"):
            raise Oops("This question has no music.")
        do = d["do"]
        if do == "pause":
            stop_music(c)
        elif do in ("play", "restart"):
            fresh = do == "restart" or not c.get("started")
            c["playing"], c["started"] = True, True
            if fresh:
                c["seek"] = c.get("seek", 0) + 1
            if info["kind"] == "spotify":
                if fresh:
                    spotify("play", spotify_uri(q["media"]), q["start"])
                else:
                    spotify("resume")
            if G["screen"] == "question" and not active(c):
                c["open"] = True

    # --- teams
    elif a == "team_add":
        name = str(d.get("name", "")).strip()[:40]
        if not name:
            raise Oops("Type a team name first.")
        if any(t["name"].lower() == name.lower() for t in G["teams"]):
            raise Oops("There is already a team called %s." % name)
        usedc = [t["color"] for t in G["teams"]]
        color = min(COLORS, key=lambda x: (usedc.count(x), COLORS.index(x)))
        G["teams"].append({"id": new_id(), "name": name, "color": color, "adjust": 0})
    elif a == "team_edit":
        t = team(d["id"])
        if not t:
            raise Oops("That team no longer exists.")
        if "name" in d:
            name = str(d["name"]).strip()[:40]
            if not name:
                raise Oops("A team needs a name.")
            if any(o is not t and o["name"].lower() == name.lower() for o in G["teams"]):
                raise Oops("There is already a team called %s." % name)
            t["name"] = name
        if "by" in d:
            t["adjust"] = t.get("adjust", 0) + int(d["by"])
    elif a == "team_remove":
        was = active(c)
        G["teams"] = [t for t in G["teams"] if t["id"] != d["id"]]
        for u in G["used"].values():
            set_split(u, {t: p for t, p in split_of(u).items() if t != d["id"]})
        if c:
            c["queue"] = [e for e in c["queue"] if e["team"] != d["id"]]
            if was == d["id"]:
                c["deadline"] = None
                if active(c):
                    start_timer(c)
    elif a == "release":
        for t in [t for t, p in phones.items() if p["team"] == d["id"]]:
            phones[t]["team"] = None

    # --- questions and settings
    elif a == "import":
        good, bad = parse_questions(d["text"].encode("utf-8") if "text" in d else bytes.fromhex(d["hex"]))
        if not good:
            raise Oops("No questions could be read. " + " ".join(bad[:3]))
        if d.get("mode") == "add":
            G["questions"] += good
        else:
            stop_music(c)
            G.update(questions=good, used={}, current=None)
            if G["screen"] in ("question", "answer"):
                G["screen"] = "board"
        reply = {"added": len(good), "problems": bad,
                 "missing": [m["why"] for m in map(media_info, good) if m and m["kind"] == "missing"]}
    elif a == "q_save":
        q = clean_question(d["q"])
        old = question(d["q"].get("id"))
        if old:
            old.update(q)
            u = G["used"].get(old["id"])
            if u and u["points"] != q["points"]:
                u["points"] = q["points"]
                set_split(u, equal_split(u["points"], u["winners"]))
        else:
            q["id"] = new_id()
            G["questions"].append(q)
    elif a == "q_remove":
        if c and c["qid"] == d["id"]:
            stop_music(c)
            G["current"], G["screen"] = None, "board"
        G["questions"] = [q for q in G["questions"] if q["id"] != d["id"]]
        G["used"].pop(d["id"], None)
    elif a == "settings":
        if "timer" in d:
            G["settings"]["timer"] = max(3, min(300, int(d["timer"])))
        if "title" in d:
            G["settings"]["title"] = str(d["title"]).strip()[:60]
        if "theme" in d:
            if d["theme"] not in THEMES:
                raise Oops("Unknown theme.")
            G["settings"]["theme"] = d["theme"]
    elif a == "new_game":
        stop_music(c)
        G.update(used={}, current=None, screen="lobby")
        for t in G["teams"]:
            t["adjust"] = 0
    else:
        raise Oops("Unknown button.")

    if a not in no_undo:
        undo_stack.append(before)
        del undo_stack[:-40]
    bump()
    return reply


def finish(c, winners):
    stop_music(c)
    c.update(open=False, deadline=None)
    u = G["used"][c["qid"]] = {"points": question(c["qid"])["points"]}
    set_split(u, equal_split(u["points"], winners))
    G["screen"] = "answer"


# ---------- what each screen is allowed to see ----------
def online(tid):
    now = time.time()
    return any(p["team"] == tid and p["streams"] > 0 and now - p["seen"] < 12 for p in phones.values())


def view(role, token=None):
    sc = scores()
    c = G["current"]
    q = question(c["qid"]) if c else None
    act = active(c) if c else None
    claimed = {p["team"] for p in phones.values() if p["team"]}
    out = {"v": version, "screen": G["screen"], "theme": G["settings"]["theme"],
           "title": G["settings"]["title"] or THEMES[G["settings"]["theme"]], "timer": G["settings"]["timer"],
           "teams": [{"id": t["id"], "name": t["name"], "color": t["color"], "score": sc[t["id"]],
                      "online": online(t["id"]), "taken": t["id"] in claimed} for t in G["teams"]]}
    cur = None
    if c and q:
        first = c["queue"][0]["at"] if c["queue"] else 0
        cur = {"id": q["id"], "category": q["category"], "points": q["points"], "open": c["open"],
               "round": c["round"], "n": c.get("n", 1), "out": c["out"], "active": act,
               "queue": [{"team": e["team"], "gap": round(e["at"] - first, 2)} for e in c["queue"]],
               "left": max(0, c["deadline"] - time.time()) if c.get("deadline") and act else None}
    out["current"] = cur
    if role == "phone":
        if cur and G["screen"] == "answer" and q["id"] in G["used"]:
            cur["split"] = split_of(G["used"][q["id"]])
        p = phones.get(token)
        out["me"] = p["team"] if p and team(p["team"]) else None
        return out
    cats = []
    for x in G["questions"]:
        if x["category"] not in cats:
            cats.append(x["category"])
    out["board"] = [{"name": n, "tiles": [{"id": x["id"], "points": x["points"], "used": x["id"] in G["used"],
                     "winners": G["used"].get(x["id"], {}).get("winners", [])}
                    for x in sorted((x for x in G["questions"] if x["category"] == n), key=lambda x: x["points"])]}
                    for n in cats]
    out["urls"] = ["http://%s:%d" % (a, port) for a in addresses]
    if cur:
        m = media_info(q)
        cur["question"] = q["question"]
        cur["playing"] = c.get("playing", False)
        cur["media"] = m if role == "host" or not m or m["kind"] != "missing" else None
        if role == "tv" and m and m["kind"] == "audio":
            cur["media"] = {"kind": "audio"}       # a file name could give the song away
        if G["screen"] == "answer" or role == "host":
            cur["answer"] = q["answer"]
        u = G["used"].get(q["id"])
        cur["winners"] = u["winners"] if u else []
        cur["split"] = split_of(u) if u else {}
        cur["rest"] = neat(u["points"] - sum(cur["split"].values())) if u else 0
    if role == "host":
        out["questions"] = [dict(x, info=media_info(x)) for x in G["questions"]]
        out["undo"] = len(undo_stack)
        out["notice"] = notice
        if cur:
            cur.update(start=q["start"], seek=c.get("seek", 0), started=c.get("started", False))
    return out


# ---------- web server ----------
FILES = {"/": "phone.html", "/host": "host.html", "/tv": "tv.html"}
LOCAL_ONLY = ("/host", "/tv", "/media/", "/export.csv")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True      # send taps and updates immediately
    timeout = 90

    def log_message(self, *a):
        pass

    def is_local(self):
        h = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        return self.client_address[0].startswith("127.") and h in ("127.0.0.1", "localhost")

    def send(self, code, body, ctype="application/json", extra=None):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        try:
            u = urlparse(self.path)
            path = unquote(u.path)
            qs = {k: v[0] for k, v in parse_qs(u.query).items()}
            if path == "/whoami":
                return self.send(200, {"app": "party-quiz", "root": ROOT if self.is_local() else ""})
            if path == "/events":
                role = qs.get("role", "phone")
                if role != "phone" and (role not in ("host", "tv") or not self.is_local()):
                    return self.send(403, {"error": "Only on the host's Mac."})
                return self.stream(role, qs.get("token", ""))
            if path.startswith(LOCAL_ONLY) and not self.is_local():
                return self.send(403, b"This page only opens on the host's Mac.", "text/plain")
            if path == "/export.csv":
                with lock:
                    body = to_csv()
                return self.send(200, body, "text/csv; charset=utf-8",
                                 {"Content-Disposition": 'attachment; filename="questions.csv"'})
            if path.startswith("/media/"):
                return self.file(os.path.join(MEDIA, os.path.basename(path)))
            name = FILES.get(path) or os.path.basename(path)
            if name == "server.py":
                return self.send(404, b"Not found", "text/plain")
            return self.file(os.path.join(APP, name))
        except (BrokenPipeError, ConnectionResetError, socket.timeout):
            self.close_connection = True

    do_HEAD = do_GET

    def file(self, full):
        if not os.path.isfile(full):
            return self.send(404, b"Not found", "text/plain")
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if full.endswith(".woff2"):
            ctype = "font/woff2"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        with open(full, "rb") as f:
            data = f.read()
        m = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range") or "")
        if m and (m.group(1) or m.group(2)) and data:      # Safari plays audio only with ranges
            n = len(data)
            a = int(m.group(1)) if m.group(1) else max(0, n - int(m.group(2)))
            b = min(int(m.group(2)), n - 1) if m.group(1) and m.group(2) else n - 1
            if a > b:
                return self.send(416, b"", ctype, {"Content-Range": "bytes */%d" % n})
            return self.send(206, data[a:b + 1], ctype,
                             {"Content-Range": "bytes %d-%d/%d" % (a, b, n), "Accept-Ranges": "bytes"})
        self.send(200, data, ctype, {"Accept-Ranges": "bytes"})

    def stream(self, role, token):
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        with lock:
            p = phones.get(token) if role == "phone" else None
            if p:
                p["streams"] += 1
                p["seen"] = time.time()
                bump(False)
        sent = -1
        try:
            while True:
                with lock:
                    if version == sent:
                        changed.wait(2)
                    body = json.dumps(view(role, token), ensure_ascii=False) if version != sent else None
                    sent = version
                self.wfile.write(("data: %s\n\n" % body if body else "event: ping\ndata: 1\n\n").encode("utf-8"))
        except OSError:
            pass
        finally:
            if p:
                with lock:
                    p["streams"] -= 1
                    bump(False)

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 20_000_000:
                self.close_connection = True
                return self.send(413, {"error": "That file is too big."})
            raw = self.rfile.read(n)
            path = urlparse(self.path).path
            try:
                if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                    raise Oops("Bad request.")
                d = json.loads(raw)
                if path == "/api/buzz":
                    buzz(d["token"], d["round"])
                    return self.send(200, {"ok": True})
                if path == "/api/ping":
                    with lock:
                        p = phones.get(d["token"])
                        if p:
                            back = time.time() - p["seen"] > 12
                            p["seen"] = time.time()
                            if back:
                                bump(False)
                    return self.send(200, {"ok": True})
                if path == "/api/join":
                    join(d["token"], d.get("team"))
                    return self.send(200, {"ok": True})
                if path == "/api/host":
                    if not self.is_local():
                        return self.send(403, {"error": "Only on the host's Mac."})
                    with lock:
                        return self.send(200, dict(host(d["action"], d), ok=True))
                self.send(404, {"error": "Not found"})
            except Oops as e:
                self.send(400, {"error": str(e)})
            except (KeyError, ValueError, TypeError) as e:
                self.send(400, {"error": "That didn't work (%s)." % type(e).__name__})
        except (BrokenPipeError, ConnectionResetError, socket.timeout):
            self.close_connection = True


def join(token, tid):
    token = str(token)[:64]
    if len(token) < 8:
        raise Oops("Please reload the page.")
    with lock:
        if tid is not None and not team(tid):
            raise Oops("That team no longer exists.")
        if tid:
            for t, p in phones.items():
                if p["team"] == tid and t != token:
                    if online(tid):
                        raise Oops("Another phone is already playing for %s. The host can free it up." % team(tid)["name"])
                    p["team"] = None
        p = phones.setdefault(token, {"team": None, "streams": 0, "seen": 0})
        p["team"], p["seen"] = tid, time.time()
        bump()


def watch_phones():
    """Refresh the screens when a phone goes quiet, e.g. because it locked."""
    last = None
    while True:
        time.sleep(2)
        with lock:
            now = [online(t["id"]) for t in G["teams"]]
            if now != last:
                last = now
                bump(False)


def find_addresses():
    """Addresses guests can reach. Wi-Fi first, so a VPN doesn't end up in the QR code."""
    found = []
    if IS_MAC:
        for i in range(8):
            try:
                r = subprocess.run(["ipconfig", "getifaddr", "en%d" % i], capture_output=True, text=True, timeout=3)
                found.append(r.stdout.strip())
            except Exception:
                break
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.0.2.1", 9))
        found.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return [a for a in dict.fromkeys(found) if a and not a.startswith(("127.", "169.254."))]


def watch_addresses():
    """The Wi-Fi can change (for example to a hotspot) while the quiz is open."""
    global addresses
    while True:
        time.sleep(5)
        a = find_addresses()
        if a != addresses:
            with lock:
                addresses = a
                bump(False)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], OSError):
            super().handle_error(request, client_address)


def main():
    global port, addresses
    os.makedirs(MEDIA, exist_ok=True)
    want = int(os.environ.get("QUIZ_PORT", "8080"))
    server = None
    for port in range(want, want + 10):
        try:
            no_proxy = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with no_proxy.open("http://127.0.0.1:%d/whoami" % port, timeout=1) as r:
                if json.load(r).get("root") == ROOT:
                    print("The quiz is already running. Opening it.")
                    webbrowser.open("http://127.0.0.1:%d/host" % port)
                    return
        except Exception:
            pass
        try:
            server = Server(("0.0.0.0", port), Handler)
            break
        except OSError:
            continue
    if not server:
        print("No free port was found. Restart the Mac and try again.")
        return
    load()
    addresses = find_addresses()
    for f in (watch_phones, watch_addresses):
        threading.Thread(target=f, daemon=True).start()
    if IS_MAC:      # keep the Mac and the TV awake while the quiz runs
        subprocess.Popen(["caffeinate", "-di", "-w", str(os.getpid())])
    url = "http://127.0.0.1:%d/host" % port
    print("\n  QUIZ IS RUNNING\n\n  Host page (this Mac):  %s" % url)
    print("  Guests' phones:        %s" % ("http://%s:%d" % (addresses[0], port) if addresses else "connect this Mac to Wi-Fi"))
    print("\n  Keep this window open while you play. To stop: press Control + C.\n")
    if not os.environ.get("QUIZ_NO_BROWSER"):
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped. The game is saved.")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Happy-path mock of the SCHNAIL REST API. Python 3.8+, standard library only.

Data folder (created on first run):
  data/bots/<name>.zip     bot archives; optional <name>.json overrides, e.g. {"race":"Zerg"}
  data/maps/<name>.scm|scx map files; optional <name>.jpg thumbnail
  data/bwapi/<ver>/BWAPI.dll   e.g. data/bwapi/4.4.0/BWAPI.dll
"""
import argparse, base64, hashlib, hmac, io, json, random, ssl, time, uuid, zipfile
from datetime import datetime
from email.parser import BytesParser
from email.policy import default
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

PREFIX = "/schnail-serv/rest"
USER = str(uuid.uuid5(uuid.NAMESPACE_URL, "mock-user"))
ELO = 1500
PIXEL = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")

def now(): return datetime.now().isoformat()
def gid(s): return str(uuid.uuid5(uuid.NAMESPACE_URL, s))
def ok(code="", msg="OK"): return {"success": True, "message": msg, "messageCode": code}

def token():
    enc = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()
    head = enc(b'{"alg":"HS256","typ":"JWT"}')
    body = enc(json.dumps({"sub": "mock@localhost", "guid": USER, "roles": ["USER"],
                           "exp": int(time.time()) + 86400}).encode())
    return f"{head}.{body}." + enc(hmac.new(b"mock", f"{head}.{body}".encode(), hashlib.sha256).digest())

class Store:
    def __init__(self, root):
        self.root = Path(root)
        for d in ("bots", "maps", "bwapi", "replays"):
            (self.root / d).mkdir(parents=True, exist_ok=True)
        self.file = self.root / "state.json"
        self.s = {"name": "Mock Player", "matches": [], "deleted": []}
        if self.file.exists():
            self.s.update(json.loads(self.file.read_text()))

    def save(self):
        self.file.write_text(json.dumps(self.s, indent=1))

    def maps(self):
        out = []
        for p in sorted((self.root / "maps").iterdir()):
            if p.suffix.lower() in (".scm", ".scx"):
                n = p.stem
                out.append({"guid": gid("map:" + p.name), "name": n, "description": n,
                    "mapFileName": p.name, "players": int(n[1]) if n[:1] == "(" and n[1:2].isdigit() else 2,
                    "version": "1.16", "enabled": True, "lastUpdate": datetime.fromtimestamp(p.stat().st_mtime).isoformat()})
        return out

    def bots(self):
        out, maps = [], [m["guid"] for m in self.maps()]
        for p in sorted((self.root / "bots").glob("*.zip")):
            guid = gid("bot:" + p.name)
            if guid in self.s["deleted"]:
                continue
            names = [n for n in zipfile.ZipFile(p).namelist() if n.lower().rsplit("/", 1)[-1] != "bwapi.dll"]
            exe = next((n for e in (".dll", ".jar", ".exe") for n in names if n.lower().endswith(e)), "")
            b = {"name": p.stem, "guid": guid, "lastUpdate": datetime.fromtimestamp(p.stat().st_mtime).isoformat(),
                 "enabled": True, "enabledByUser": True, "practiceOnly": False, "race": "Random",
                 "description": "", "author": "local", "botExecutable": exe,
                 "botType": {"jar": "CLIENT_JAR", "exe": "CLIENT_EXE"}.get(exe[-3:].lower(), "DLL"),
                 "bwapiVersion": "4.4.0", "mapGuids": maps, "elo": ELO}
            side = p.with_suffix(".json")
            if side.exists():
                b.update(json.loads(side.read_text()))
            out.append(b)
        return out

    def bot(self, guid): return next((b for b in self.bots() if b["guid"] == guid), None)
    def botzip(self, guid): return next(p for p in (self.root / "bots").glob("*.zip") if gid("bot:" + p.name) == guid)

    def save_bot(self, name, f, path=None):
        """Create or update a bot from multipart upload fields."""
        path = path or self.root / "bots" / (Path(name).name + ".zip")
        if "file" in f:
            path.write_bytes(f["file"])
        side = path.with_suffix(".json")
        meta = json.loads(side.read_text()) if side.exists() else {}
        for src, dst in (("race", "race"), ("author", "author"), ("description", "description"),
                         ("executable", "botExecutable"), ("bottype", "botType"), ("botType", "botType"),
                         ("bwapiVersion", "bwapiVersion")):
            if src in f: meta[dst] = f[src]
        for src, dst in (("enabledbyuser", "enabledByUser"), ("practiceonly", "practiceOnly")):
            if src in f: meta[dst] = f[src].lower() == "true"
        side.write_text(json.dumps(meta))
        if "bwapifile" in f:
            d = self.root / "bwapi" / gid("bot:" + path.name); d.mkdir(exist_ok=True)
            (d / "BWAPI.dll").write_bytes(f["bwapifile"])
        guid = gid("bot:" + path.name)
        if guid in self.s["deleted"]:
            self.s["deleted"].remove(guid); self.save()

    def add_match(self, f):
        guid = str(uuid.UUID(f["matchguid"])) if f.get("matchguid") else str(uuid.uuid4())
        if "file" in f:
            (self.root / "replays" / f"{guid}.rep").write_bytes(f["file"])
        b = self.bot(f.get("botguid")) or {}
        m = next((m for m in self.maps() if m["guid"] == f.get("mapguid")), {})
        self.s["matches"].insert(0, {"matchGuid": guid, "matchDate": now(), "botGuid": f.get("botguid", ""),
            "botName": b.get("name", ""), "userGuid": f.get("playerguid", USER), "userDisplayName": self.s["name"],
            "mapname": m.get("name", ""), "mapGuid": f.get("mapguid", ""), "winner": int(f.get("winner") or 0),
            "gameType": f.get("gametype", "PRACTICE"), "userRace": f.get("humanrace", "Random"),
            "botRace": f.get("botrace", "Random")})
        self.save()

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def send(self, data, ctype="application/json", status=200, filename=None):
        if not isinstance(data, (bytes, str)): data = json.dumps(data)
        if isinstance(data, str): data = data.encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(data)

    def sendfile(self, p):
        self.send(Path(p).read_bytes(), "application/octet-stream", filename=Path(p).name)

    def read_body(self):
        if "chunked" in self.headers.get("Transfer-Encoding", "").lower():
            buf = b""
            while True:
                n = int(self.rfile.readline().split(b";")[0], 16)
                if n == 0:
                    while self.rfile.readline() not in (b"\r\n", b"\n", b""): pass
                    return buf
                buf += self.rfile.read(n); self.rfile.readline()
        return self.rfile.read(int(self.headers.get("Content-Length") or 0))

    def fields(self):
        raw, ctype = self.read_body(), self.headers.get("Content-Type", "")
        if ctype.startswith("multipart/"):
            msg = BytesParser(policy=default).parsebytes(b"Content-Type: " + ctype.encode() + b"\r\n\r\n" + raw)
            out = {}
            for part in msg.iter_parts():
                key = part.get_param("name", header="content-disposition")
                val = part.get_payload(decode=True)
                out[key] = val if key in ("file", "bwapifile") else val.decode()
            return out
        try: return json.loads(raw or b"{}")
        except ValueError: return {}

    def handle_any(self):
        url = urlsplit(self.path)
        path = url.path[len(PREFIX):] if url.path.startswith(PREFIX) else url.path
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        f = self.fields()
        try:
            self.route(path.rstrip("/"), q, f)
        except Exception as e:
            self.log_error("%s: %r", path, e)
            self.send({"success": False, "message": f"mock: {e!r}", "messageCode": ""}, status=500)
    do_GET = do_POST = handle_any

    def route(self, p, q, f):
        st, S = self.server.store, self.send
        guid = q.get("guid", "")
        season = lambda: S({"key": q.get("key"), **({"value": "0"} if q.get("key") == "current_season" else {})})
        # users
        if p in ("/user/auth", "/user/refreshAuthToken"):
            return S(dict(ok(), token=token(), guid=USER))
        if p in ("/user/register", "/user/logout"): return S("OK", "text/plain")
        if p == "/user/userProfileData": return S({"displayName": st.s["name"]})
        if p == "/user/changeProfileData":
            st.s["name"] = f.get("newDisplayName") or st.s["name"]; st.save()
            return S(ok("SCH-000072"))
        if p.startswith("/user/"): return S(ok())
        # not in the API spec, so these response shapes are guesses
        if p.startswith("/translation/"): return S([])
        if p == "/admin/submitbugreport": return S(ok())
        # server info
        if p == "/version":
            return S({"serverVersion": "0.3.1.3", "clientVersion": self.server.args.client_version,
                      "clientBuild": self.server.args.client_build})
        if p == "/version/test": return S("Server up", "text/plain")
        if p == "/props/getproperty": return season()
        if p == "/ads/adInfos": return S([])
        if p == "/ads/getimg": return S(PIXEL, "image/gif")
        # maps
        if p == "/maps/mapInfos": return S(st.maps())
        if p in ("/maps/requestMapFile", "/maps/requestThumbnailFile"):
            m = next(m for m in st.maps() if m["guid"] == guid)
            file = st.root / "maps" / m["mapFileName"]
            if p.endswith("MapFile"): return self.sendfile(file)
            jpg = file.with_suffix(".jpg")
            return self.sendfile(jpg) if jpg.exists() else S(PIXEL, "application/octet-stream")
        if p == "/maps/verifyMap": return S(True)
        # bots
        if p == "/bots/botInfos": return S(st.bots())
        if p == "/bots/botInfoByGuid": return S([b for b in st.bots() if b["guid"] == guid])
        if p == "/bots/botInfosForAuthor": return S(st.bots())
        if p == "/bots/requestBotFile": return self.sendfile(st.botzip(guid))
        if p == "/bots/requestBwapiFile":
            own = st.root / "bwapi" / guid / "BWAPI.dll"
            return self.sendfile(own if own.exists() else st.root / "bwapi" / st.bot(guid)["bwapiVersion"] / "BWAPI.dll")
        if p == "/bots/upload":
            st.save_bot(f["botname"], f); return S(ok("SCH-000015", "Bot upload successful"))
        if p == "/bots/updateBot":
            st.save_bot(None, f, st.botzip(f["botGuid"])); return S(ok("SCH-000023", "Bot update successful!"))
        if p == "/bots/deleteBot":
            st.s["deleted"].append(f["guid"]); st.save(); return S(ok("SCH-000017"))
        # matches
        matches = st.s["matches"]
        if p == "/matches/getrankedopponent":
            pool = [b for b in st.bots() if b["enabledByUser"] and not b["practiceOnly"]]
            return S({"opponentGuid": random.choice(pool)["guid"], "matchGuid": str(uuid.uuid4())})
        if p == "/matches/upload":
            st.add_match(f); return S(ok("SCH-000049", "Replay upload successful"))
        if p == "/matches/uploadRanked":
            st.add_match(f)
            return S({"userGuid": USER, "newElo": ELO, "eloChange": 0, "winner": f.get("winner", "0")})
        if p == "/matches/getreplayfile":
            return self.sendfile(st.root / "replays" / f"{uuid.UUID(guid)}.rep")
        if p in ("/matches/geteloforuser", "/matches/geteloforbot"): return S({"guid": guid, "elo": ELO})
        if p == "/matches/getmatchdata":
            rows = [m for m in matches if all(not f.get(k) or m[k] == f[k] for k in ("userGuid", "botGuid"))]
            o = f.get("offset") or 0
            return S({"numberOfMatches": len(rows), "matchDataList": rows[o:o + (f.get("maxResults") or 20)]})
        if p == "/matches/searchmatches":
            keys = (("botGuids", "botGuid"), ("mapGuids", "mapGuid"), ("gameTypes", "gameType"),
                    ("botRaces", "botRace"), ("playerRaces", "userRace"))
            rows = [m for m in matches if all(not f.get(a) or m[b] in f[a] for a, b in keys)]
            o = f.get("offset") or 0
            page = [dict(m, mapName=m["mapname"], playerName=m["userDisplayName"], playerRace=m["userRace"],
                         winner=str(m["winner"]), season="0") for m in rows[o:o + (f.get("maxResults") or 20)]]
            return S({"resultCount": len(rows), "matchDataList": page})
        if p in ("/matches/leaderboard", "/matches/humanleaderboard"):
            def row(ms, **extra):
                r = sum(m["gameType"] == "RANKED" for m in ms)
                return dict(extra, elo=ELO, totalGamesPlayed=len(ms), rankedGamesPlayed=r,
                            practiceGamesPlayed=len(ms) - r, rankedWinPercentage=0.0)
            if p.endswith("humanleaderboard"): return S([row(matches, displayName=st.s["name"])])
            return S([row([m for m in matches if m["botGuid"] == b["guid"]], botName=b["name"], race=b["race"],
                          practiceOnly=b["practiceOnly"], lastUpdated=b["lastUpdate"]) for b in st.bots()])
        if p in ("/matches/botnamelookup", "/matches/mapnamelookup"):
            kind = "bot" if "bot" in p else "map"
            items = st.bots() if kind == "bot" else st.maps()
            pre = q.get("prefix", "").lower()
            return S([{kind + "Guid": x["guid"], kind + "Name": x["name"]} for x in items
                      if x["name"].lower().startswith(pre)])
        S({"success": False, "message": "mock: unknown endpoint", "messageCode": ""}, status=404)

if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--host", default="127.0.0.1"); a.add_argument("--port", type=int, default=8181)
    a.add_argument("--data", default="data")
    a.add_argument("--client-version", default="0.5.2.8"); a.add_argument("--client-build", default="528")
    a.add_argument("--cert"); a.add_argument("--key")
    args = a.parse_args()
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    srv.store, srv.args = Store(args.data), args
    if args.cert:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(args.cert, args.key)
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    print(f"SCHNAIL mock on {'https' if args.cert else 'http'}://{args.host}:{args.port}{PREFIX}  data: {Path(args.data).resolve()}")
    srv.serve_forever()

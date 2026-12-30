#!/usr/bin/env python3
"""Make SCHNAIL's login work over http://. Usage: python3 patch_client.py schnail-client.exe
Writes schnail-client-http.exe and leaves the original untouched."""
import io, struct, sys, zipfile
from pathlib import Path

TARGET = "com/makingcomputerdothings/cstompclient/connector/SchnailServerConnector.class"
def utf8(s): return b"\x01" + struct.pack(">H", len(s)) + s

src = Path(sys.argv[1])
data = src.read_bytes()
zin = zipfile.ZipFile(io.BytesIO(data))
start = min(i.header_offset for i in zin.infolist())   # the Windows launcher sits before the jar
old, new = utf8(b"javax/net/ssl/HttpsURLConnection"), utf8(b"java/net/HttpURLConnection")
if zin.read(TARGET).count(old) != 1:
    sys.exit("Unexpected client version (or already patched). Nothing written.")
out = io.BytesIO()
with zipfile.ZipFile(out, "w") as zout:
    for info in zin.infolist():
        body = zin.read(info)
        if info.filename == TARGET:
            body = body.replace(old, new)
        zout.writestr(info, body)
dst = src.with_name(src.stem + "-http" + src.suffix)
dst.write_bytes(data[:start] + out.getvalue())
print("Wrote", dst)

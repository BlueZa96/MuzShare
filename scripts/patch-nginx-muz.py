#!/usr/bin/env python3
"""Insert /muz (Hub) and /nd (Navidrome) into sportsoftwiki.ru HTTPS server in global nginx."""
from pathlib import Path

CONF = Path("/home/ygadmin/projects/ygame-nginx-global/nginx/nginx.conf")
BLOCK_FILE = Path(__file__).with_name("nginx-muz.snippet.conf")

text = CONF.read_text()
if "# >>> homemusic" in text:
    print("already patched")
    raise SystemExit(0)

needle = (
    '        add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;\n'
    "\n"
    "        location / {\n"
    "            set $docmost http://sportsoft-wiki-docmost-1:3000;"
)
idx = text.find(needle)
if idx < 0:
    raise SystemExit("needle not found (Docmost HTTPS block)")
insert_at = text.find("        location / {", idx)
block = BLOCK_FILE.read_text()
if not block.endswith("\n"):
    block += "\n"
CONF.write_text(text[:insert_at] + block + text[insert_at:])
print("patched", CONF, "at", insert_at)

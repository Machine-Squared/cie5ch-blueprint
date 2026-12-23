#!/usr/bin/env python3
"""Tiny ha-mcp client: ha_mcp.py <tool> '<json args>'  -> prints tool text result.
URL from ~/.config/opencode/secrets/ha-mcp-url (the URL is the credential)."""
import json, sys, os, urllib.request
U = open(os.path.expanduser('~/.config/opencode/secrets/ha-mcp-url')).read().strip()
def post(body, sid=None):
    h = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream'}
    if sid: h['mcp-session-id'] = sid
    r = urllib.request.urlopen(urllib.request.Request(U, json.dumps(body).encode(), h), timeout=300)
    raw = r.read().decode()
    for line in raw.splitlines():
        if line.startswith('data:'): raw = line[5:]
    return r.headers.get('mcp-session-id'), (json.loads(raw) if raw.strip() else None)
sid, _ = post({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "cli", "version": "1"}}})
post({"jsonrpc": "2.0", "method": "notifications/initialized"}, sid)
_, res = post({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": sys.argv[1], "arguments": json.loads(sys.argv[2] if len(sys.argv) > 2 else '{}')}}, sid)
r = res.get('result', res)
for c in r.get('content', []):
    print(c.get('text', c))
if 'error' in res: print(res['error'])

#!/usr/bin/env python3
"""A minimal MCP server over stdio for tests/test_site_golden.py: it lists the tools in the JSON file given as
its argument and nothing else. Never calls anything, never touches the network."""

import json
import sys

TOOLS = json.loads(open(sys.argv[1], encoding="utf-8").read())
EMPTY = {"resources/list": {"resources": []}, "prompts/list": {"prompts": []},
         "resources/templates/list": {"resourceTemplates": []}}

for line in sys.stdin:
    if not line.strip():
        continue
    message = json.loads(line)
    if "id" not in message:
        continue
    method = message["method"]
    if method == "initialize":
        result = {"protocolVersion": message["params"]["protocolVersion"], "capabilities": {"tools": {}},
                  "serverInfo": {"name": "fixture", "version": "1.2.3"}}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method in EMPTY:
        result = EMPTY[method]
    else:
        print(json.dumps({"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32601, "message": "not found"}}), flush=True)
        continue
    print(json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": result}), flush=True)

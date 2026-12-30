"""python -m server            run the dashboard
python -m server password   read a password from stdin and print its hash for ADMIN_HASH"""
import sys

import uvicorn

from .app import create_app, hash_password

if sys.argv[1:] == ["password"]:
    print(hash_password(sys.stdin.readline().rstrip("\n")))
else:
    uvicorn.run(create_app(), host="0.0.0.0", port=8000, access_log=False, server_header=False, timeout_graceful_shutdown=5)

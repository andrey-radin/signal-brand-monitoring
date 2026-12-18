"""Windows interactive task entry point for the local monitoring server."""
import os
import socket
import sys
from pathlib import Path


if __name__ == '__main__':
    root = Path(__file__).resolve().parent
    os.chdir(root)
    with socket.socket() as probe:
        if probe.connect_ex(('127.0.0.1', 8000)) == 0:
            sys.exit(0)
    (root / '.anchor7').mkdir(exist_ok=True)
    with (root / '.anchor7/server.log').open('a', encoding='utf-8', buffering=1) as log:
        sys.stdout = sys.stderr = log
        import uvicorn

        uvicorn.run('src.api:app', host='127.0.0.1', port=8000, access_log=False)

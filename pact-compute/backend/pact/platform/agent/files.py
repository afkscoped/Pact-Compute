"""The agent's side of private input files: fetch the rows of the current attempt, return one signed output, delete both.

Nothing here prints names, digests or content. A refused lease (cancelled, replaced, withdrawn or expired) is final."""
import hashlib
import json
import shutil
import time
import urllib.error
import urllib.request
from pathlib import Path

MAX_ROWS, MAX_ROW_BYTES, MAX_OUTPUT = 32, 1_000_000, 4_000_000
ATTEMPTS = 3


class FileError(Exception):
    pass


class Files:
    def __init__(self, server, token, send=None, pause=2.0):
        self.server, self.token, self.pause = server.rstrip('/'), token, pause
        self.send = send or self._send

    def _send(self, method, path, body=None, headers=None, limit=MAX_ROW_BYTES):
        request = urllib.request.Request(self.server + path, data=body, method=method, headers={'Authorization': 'Bearer ' + self.token, **(headers or {})})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.status, response.read(limit + 1)
        except urllib.error.HTTPError as error:
            return error.code, b''

    def _try(self, method, path, stopped, **kw):
        for i in range(ATTEMPTS):
            if stopped():
                raise FileError('Stopped before the files were ready.')
            try:
                status, data = self.send(method, path, **kw)
                if status == 200:
                    return data
                if status < 500:
                    raise FileError('The server no longer allows this attempt to use the files.')
            except OSError:
                pass
            if i < ATTEMPTS - 1:
                time.sleep(self.pause * (i + 1))
        raise FileError('The file transfer failed three times.')

    def pull(self, spec, folder, stopped=lambda: False):
        """Fetch and verify every row into folder/inputs. Returns the seconds it took."""
        began, base = time.perf_counter(), f'/api/v2/agent/workloads/{spec["id"]}/inputs'
        target = Path(folder) / 'inputs'
        shutil.rmtree(target, ignore_errors=True)
        target.mkdir(parents=True)
        raw = self._try('GET', f'{base}?fence={int(spec["fence"])}', stopped)
        lease = json.loads(raw)
        rows = lease['rows']
        if lease['digest'] != spec['params'].get('inputs_sha256') or not 1 <= len(rows) <= MAX_ROWS:
            raise FileError('The input manifest does not match the job.')
        for row in rows:
            number = row['row']
            if type(number) is not int or number < 0:
                raise FileError('The input manifest does not match the job.')
            data = self._try('GET', f'{base}/{number}?fence={int(spec["fence"])}', stopped)
            if len(data) != row['bytes'] or len(data) > MAX_ROW_BYTES or hashlib.sha256(data).hexdigest() != row['sha256']:
                raise FileError('A received image does not match its digest.')
            (target / f'{number}.png').write_bytes(data)
        (target / 'manifest.json').write_bytes(raw)
        return time.perf_counter() - began

    def push(self, spec, folder, stopped=lambda: False):
        path = Path(folder) / 'output.json'
        if not path.is_file() or path.stat().st_size > MAX_OUTPUT:
            raise FileError('The job finished without a usable output file.')
        raw = path.read_bytes()
        self._try('POST', f'/api/v2/agent/workloads/{spec["id"]}/output?fence={int(spec["fence"])}', stopped, body=raw,
                  headers={'Content-Type': 'application/octet-stream', 'X-Content-SHA256': hashlib.sha256(raw).hexdigest()})

    @staticmethod
    def forget(folder):
        shutil.rmtree(Path(folder) / 'inputs', ignore_errors=True)
        (Path(folder) / 'output.json').unlink(missing_ok=True)

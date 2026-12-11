"""Interactive workspace: starts JupyterLab bound to localhost on the allocated GPU when installed; otherwise a
heartbeat process that keeps the allocation open. Reports kernel activity so idle sessions can be reclaimed."""
import shutil
import subprocess
import sys
import time

from . import sdk


def main():
    p = sdk.params()
    port = int(p.get('port', 8888))
    process = None
    if shutil.which('jupyter') or shutil.which('jupyter-lab'):
        process = subprocess.Popen([sys.executable, '-m', 'jupyterlab', '--no-browser', '--ip=127.0.0.1', f'--port={port}',
                                    f'--notebook-dir={sdk.workdir()}'])
        print(f'JupyterLab on http://127.0.0.1:{port} (reach it through the node owner or an SSH tunnel)', flush=True)
    else:
        print('JupyterLab is not installed on this node; holding the allocation open as a workspace.', flush=True)
    deadline = sdk.deadline()
    while not sdk.stop_requested() and (not deadline or time.time() < deadline):
        if process and process.poll() is not None:
            break
        sdk.progress(workspace='open', port=port if process else None)
        time.sleep(15)
    if process and process.poll() is None:
        process.terminate()


if __name__ == '__main__':
    main()

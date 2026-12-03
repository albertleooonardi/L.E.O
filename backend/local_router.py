"""Per-user 9Router child processes for personal installs. Docker deployments keep using sandboxd."""
import asyncio
import hashlib
import json
import os
import re
import shutil
import socket
from pathlib import Path

from .ninerouter import NineRouter, RouterError


class LocalRouters:
    # Seconds before starting a router that exited on its own again; longer when it had only just started.
    restart_delay = 1
    crash_loop_delay = 30
    crash_loop_seconds = 60

    def __init__(self, data_dir, entry):
        self.home = Path(data_dir) / 'routers'
        self.entry = Path(entry).resolve()
        self.processes = {}
        self.locks = {}
        self.passwords = {}
        self.watchers = {}

    def directory(self, uid):
        if not re.fullmatch(r'[a-zA-Z0-9-]{1,64}', uid):
            raise RouterError('Invalid local router user ID')
        directory = self.home / uid
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        return directory

    async def ensure_router(self, uid, password):
        async with self.locks.setdefault(uid, asyncio.Lock()):
            directory = self.directory(uid)
            endpoint = directory / 'endpoint.json'
            try:
                port = json.loads(endpoint.read_text())['port']
                if type(port) is not int or not 1024 <= port <= 65535:
                    raise ValueError('Invalid saved port')
            except FileNotFoundError:
                with socket.socket() as listener:
                    listener.bind(('127.0.0.1', 0))
                    port = listener.getsockname()[1]
                endpoint.write_text(json.dumps({'port': port}) + '\n')
            except (ValueError, KeyError, TypeError) as exc:
                raise RouterError(f'Invalid local router endpoint file: {endpoint}') from exc
            url = f'http://127.0.0.1:{port}'
            process = self.processes.get(uid)
            if process and process.returncode is None:
                return url
            node = shutil.which('node')
            if not node or not self.entry.is_file():
                raise RouterError('Local model router is not installed. Run ./setup.sh, then ./start.sh.')
            # Never attach to an unrelated service that happens to occupy our saved port.
            try:
                with socket.socket() as listener:
                    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    listener.bind(('127.0.0.1', port))
            except OSError as exc:
                raise RouterError(f'Local model router port {port} is busy. Stop the other process and restart L.E.O.') from exc
            env = {**os.environ, 'DATA_DIR': str(directory), 'PORT': str(port), 'HOSTNAME': '127.0.0.1',
                   'BASE_URL': url, 'NEXT_PUBLIC_BASE_URL': url, 'NODE_ENV': 'production',
                   'INITIAL_PASSWORD': password, 'REQUIRE_API_KEY': 'true', 'ENABLE_REQUEST_LOGS': 'false'}
            for key in ('JWT_SECRET', 'API_KEY_SECRET', 'MACHINE_ID_SALT'):
                env[key] = hashlib.sha256(f'{key}:{password}'.encode()).hexdigest()
            try:
                with (directory / 'router.log').open('ab') as log:
                    process = await asyncio.create_subprocess_exec(node, str(self.entry), env=env,
                                                                   stdout=log, stderr=asyncio.subprocess.STDOUT)
                self.processes[uid] = process
                await self.started(process, url, password)
            except asyncio.CancelledError:
                await self.delete_router(uid)
                raise
            except (RouterError, OSError):
                await self.delete_router(uid)
                raise RouterError(f'Local model router could not start. See {directory / "router.log"}.') from None
            self.passwords[uid] = password
            self.watchers[uid] = asyncio.create_task(self.watch(uid, process))
            return url

    @staticmethod
    async def started(process, url, password):
        """Wait for the child to answer, failing as soon as it exits instead of after the whole boot timeout."""
        ready = asyncio.create_task(NineRouter(url, password).wait_ready())
        exited = asyncio.create_task(process.wait())
        try:
            await asyncio.wait({ready, exited}, return_when=asyncio.FIRST_COMPLETED)
            if exited.done() or process.returncode is not None:
                raise RouterError('The local model router exited during startup.')
            ready.result()
        finally:
            for task in (ready, exited):
                task.cancel()
            await asyncio.gather(ready, exited, return_exceptions=True)

    async def watch(self, uid, process):
        """Start a router that exited on its own again (sandboxd's routers get this from Docker's restart policy)."""
        loop = asyncio.get_running_loop()
        began = loop.time()
        await process.wait()
        if self.processes.get(uid) is not process:  # Stopped on purpose, or already replaced.
            return
        quick = loop.time() - began < self.crash_loop_seconds
        print(f'L.E.O.: the model router of user {uid} exited ({process.returncode}); starting it again')
        await asyncio.sleep(self.crash_loop_delay if quick else self.restart_delay)
        if self.processes.get(uid) is not process:
            return
        try:
            await self.ensure_router(uid, self.passwords[uid])
        except RouterError as exc:  # Model calls through the CLI relay and Settings → Models try again later.
            print(f'L.E.O.: could not restart the model router of user {uid}: {exc}')

    async def delete_router(self, uid):
        """Stop the child; preserve its credentials and database for the next launch."""
        process = self.processes.pop(uid, None)
        if process and process.returncode is None:
            try:
                process.terminate()
                await asyncio.wait_for(process.wait(), 5)
            except ProcessLookupError:
                pass
            except TimeoutError:
                process.kill()
                await process.wait()

    async def close(self):
        watchers = list(self.watchers.values())
        self.watchers.clear()
        for watcher in watchers:
            watcher.cancel()
        await asyncio.gather(*(self.delete_router(uid) for uid in list(self.processes)))
        await asyncio.gather(*watchers, return_exceptions=True)

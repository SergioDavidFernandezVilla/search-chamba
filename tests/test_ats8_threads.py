import asyncio
import threading
import unittest

from backend.mcp_server import mcp_handler


class HandlerTests(unittest.IsolatedAsyncioTestCase):
    async def test_parallel_reads_and_main_thread_writes(self):
        gate = threading.Barrier(2, timeout=5)

        def read():
            gate.wait()
            return threading.get_ident()

        handler = mcp_handler(read)
        workers = await asyncio.gather(handler(), handler())
        self.assertEqual(len(set(workers)), 2)
        self.assertNotIn(threading.get_ident(), workers)
        self.assertEqual(await mcp_handler(threading.get_ident, write=True)(), threading.get_ident())

    async def test_preview_burst_leaves_reads_available(self):
        release = threading.Event()
        busy = asyncio.Event()
        loop = asyncio.get_running_loop()
        lock = threading.Lock()
        started = []

        def preview(i):
            with lock:
                started.append(i)
                if len(started) == 2:
                    loop.call_soon_threadsafe(busy.set)
            if not release.wait(10):
                raise TimeoutError()
            return i

        handler = mcp_handler(preview, preview=True)
        tasks = [asyncio.create_task(handler(i)) for i in range(64)]
        try:
            await asyncio.wait_for(busy.wait(), 5)
            self.assertEqual(await asyncio.wait_for(mcp_handler(str)(123), 5), "123")
            self.assertEqual(len(started), 2)
        finally:
            release.set()
            results = await asyncio.gather(*tasks)
        self.assertEqual(results, list(range(64)))

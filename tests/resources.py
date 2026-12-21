"""Exercise the local monitor with isolated resource limits. No OS settings change."""
import asyncio
import sys
import tempfile
import time
import unittest
from contextlib import suppress
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop"))
import server


class ResourceTests(unittest.IsolatedAsyncioTestCase):
    async def case(self, free, age, reason):
        with tempfile.TemporaryDirectory(dir=".work") as d:
            folder = Path(d) / "job"
            folder.mkdir()
            (folder / "test").write_bytes(b"synthetic")
            process = Mock()
            process.is_alive.side_effect = lambda: not process.terminate.called
            pipe = Mock()
            pipe.poll.return_value = False
            now = time.monotonic()
            job = dict(process=process, pipe=pipe, last=now, start=now - age,
                       status={"phase": "infer"}, dir=folder)
            with patch.object(server, "job", job), patch.object(
                server.psutil, "virtual_memory", return_value=SimpleNamespace(available=free)
            ):
                task = asyncio.create_task(server.monitor())
                try:
                    await asyncio.sleep(0.8)
                    self.assertEqual(job["status"], {"error": reason})
                    process.terminate.assert_called_once()
                    pipe.close.assert_called_once()
                    self.assertFalse(folder.exists())
                finally:
                    task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task

    async def test_memory(self):
        await self.case(390_000_000, 10, "memory")

    async def test_time(self):
        await self.case(2_000_000_000, 7201, "timeout")


if __name__ == "__main__":
    unittest.main()

"""Live video. Keeps only the camera's newest frame, so a slow viewer skips frames instead of falling behind."""
import asyncio
import logging
import time

import httpx

log = logging.getLogger("energy")
IDLE_S, MAX_FRAME = 6, 3_000_000


def take_frames(buf: bytearray):
    """Removes complete frames from the camera's multipart stream and returns the newest one."""
    newest = None
    while (end := buf.find(b"\r\n\r\n")) >= 0:
        size = 0
        for line in bytes(buf[:end]).split(b"\r\n"):
            if line.lower().startswith(b"content-length:"):
                size = int(line.split(b":")[1])
        if not 0 < size <= MAX_FRAME:
            raise ValueError("bad frame size")
        if len(buf) < end + 4 + size:
            break
        newest = bytes(buf[end + 4:end + 4 + size])
        del buf[:end + 4 + size]
    if len(buf) > MAX_FRAME + 1000:
        raise ValueError("frame too large")
    return newest


class Live:
    """One connection to the camera, shared by all viewers and closed when nobody asks for frames."""

    def __init__(self, url, headers):
        self.url, self.headers = url, headers
        self.seq, self.frame, self.wanted, self.task = 0, b"", 0.0, None
        self.new = asyncio.Condition()

    async def _run(self):
        try:
            async with httpx.AsyncClient(headers=self.headers, timeout=httpx.Timeout(20, connect=10)) as c, c.stream("GET", self.url + "/stream") as r:
                r.raise_for_status()
                buf = bytearray()
                async for part in r.aiter_raw():
                    buf += part
                    f = take_frames(buf)
                    if f:
                        async with self.new:
                            self.frame, self.seq = f, self.seq + 1
                            self.new.notify_all()
                    if time.monotonic() - self.wanted > IDLE_S:
                        return
        except (httpx.HTTPError, ValueError) as e:
            log.warning("live video stopped: %s", type(e).__name__)

    async def next(self, after, timeout=15):
        """The newest frame that is not number `after`, or None if the camera does not answer."""
        self.wanted = time.monotonic()
        if not self.task or self.task.done():
            after = self.seq  # whatever is stored is old
            self.task = asyncio.create_task(self._run())
        try:
            async with asyncio.timeout(timeout), self.new:
                await self.new.wait_for(lambda: self.seq != after)
                return self.seq, self.frame
        except TimeoutError:
            return None

    async def close(self):
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)

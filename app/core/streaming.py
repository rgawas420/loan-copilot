"""Server-sent event streams that end cleanly when the browser goes away (the Stop button, or a voice interruption).

The chat, recommendation and Document Chat routes stream from a plain generator whose `finally` settles the request
("stopped"), records what was used and closes the model provider's stream. Starlette, on a client disconnect, cancels
the task that reads the generator; a plain generator handed to StreamingResponse is then simply never resumed or
closed, so its `finally` does not run: the request stayed "reserved" (holding a concurrency slot and its budget until
the reservation expired, 15 minutes) and the provider's stream was left to run (VOICE_ASSISTANT_AUDIT.md section 8).

close_on_disconnect(gen) reads the generator one step at a time in a worker thread and, when the stream ends for any
reason (finished, the client gone, a cancellation), closes it in a worker thread too, after any step in progress has
returned, shielded from the cancellation so it always happens."""
import threading
from typing import AsyncIterator, Iterator

import anyio

_END = object()


async def close_on_disconnect(gen: Iterator) -> AsyncIterator:
    lock = threading.Lock()                      # a step and the close never run at the same time

    def step():
        with lock:
            return next(gen, _END)

    def close():
        with lock:                               # waits for a step still running (a model call) to return
            gen.close()                          # GeneratorExit at its yield: its `finally` runs

    try:
        while True:
            item = await anyio.to_thread.run_sync(step)
            if item is _END:
                return
            yield item
    finally:
        with anyio.CancelScope(shield=True):
            await anyio.to_thread.run_sync(close)

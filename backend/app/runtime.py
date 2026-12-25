import asyncio
import selectors
import sys
from collections.abc import Callable


def configure_event_loop() -> None:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


def run_async(factory: Callable[[], asyncio.Future] | Callable[[], object]) -> None:
    configure_event_loop()
    if sys.platform == "win32":
        loop = asyncio.SelectorEventLoop(selectors.SelectSelector())
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(factory())  # type: ignore[arg-type]
        finally:
            loop.close()
        return
    asyncio.run(factory())  # type: ignore[arg-type]

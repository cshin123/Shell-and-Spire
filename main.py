"""Shell & Spire: run with `python main.py`.

The async main loop also lets pygbag build this into a browser version later.
"""
import asyncio

from game.engine.app import App
from game.scenes.title import TitleScene


async def main():
    app = App()
    app.push(TitleScene(app))
    await app.run()


if __name__ == "__main__":
    asyncio.run(main())

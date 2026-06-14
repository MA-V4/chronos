import asyncio
import websockets


async def main():
    async with websockets.connect("ws://localhost:8001/ws/events") as ws:
        print("connected, watching for job events...")
        async for message in ws:
            print(message)


asyncio.run(main())
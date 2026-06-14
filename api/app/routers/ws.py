import asyncio
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from redis.exceptions import TimeoutError as RedisTimeoutError

from app.core.redis_client import get_redis
from app.services.events import EVENTS_CHANNEL

logger = logging.getLogger(__name__)

router = APIRouter(tags=["websocket"])


@router.websocket("/ws/events")
async def job_events(websocket: WebSocket):
    await websocket.accept()

    redis = get_redis()
    pubsub = redis.pubsub()
    await pubsub.subscribe(EVENTS_CHANNEL)

    try:
        while True:
            try:
                message = await pubsub.get_message(timeout=None)
            except RedisTimeoutError:
                continue

            if message is None:
                await asyncio.sleep(0.01)
                continue

            if message.get("type") != "message":
                continue

            data = message["data"]
            if isinstance(data, bytes):
                data = data.decode("utf-8")
            await websocket.send_text(data)

    except WebSocketDisconnect:
        logger.info("websocket client disconnected")
    except Exception:
        logger.exception("error in /ws/events")
    finally:
        await pubsub.unsubscribe(EVENTS_CHANNEL)
        await pubsub.aclose()
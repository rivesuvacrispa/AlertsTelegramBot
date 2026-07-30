import os
import json
import asyncio
import logging
from http import HTTPMethod

import httpx
from telegram.request import HTTPXRequest

from dotenv import load_dotenv

from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    MessageHandler,
    ContextTypes,
    filters,
)

load_dotenv()

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(message)s",
    level=logging.INFO
)

logger = logging.getLogger(__name__)

BOT_TOKEN = os.getenv("BOT_TOKEN")
POLL_TIMER = min(int(os.getenv("POLL_TIMER", 30)), 30)
BASE_URL = os.getenv("BASE_URL")
HEALTH_URL = os.getenv("HEALTH_URL")
USERS_URL = os.getenv("USERS_URL")
ORDERS_URL = os.getenv("ORDERS_URL")
PROXY_URL = os.getenv("PROXY_URL")

CHAT_FILE = "storage/chats.json"

os.makedirs("storage", exist_ok=True)


def load_chats():
    if not os.path.exists(CHAT_FILE):
        save_chats([])
        return []

    try:
        with open(CHAT_FILE, "r") as f:
            data = json.load(f)

            if isinstance(data, list):
                return data

    except json.JSONDecodeError:
        logger.warning(
            "Файл с чатами поврежден, восстановление..."
        )

    except Exception as e:
        logger.error(
            f"Не удалось получить список чатов: {e}"
        )

    save_chats([])

    return []


def save_chats(chats):
    try:
        with open(CHAT_FILE, "w") as f:
            json.dump(chats, f)

    except Exception as e:
        logger.error(
            f"Не удалось сохранить список чатов: {e}"
        )


def add_chat(chat_id):
    chats = load_chats()

    if chat_id not in chats:
        chats.append(chat_id)
        save_chats(chats)

        logger.info(
            f"Сохранен чат: {chat_id}"
        )


async def broadcast(app, text):
    chats = load_chats()

    for chat in chats:
        try:
            await app.bot.send_message(
                chat_id=chat,
                text=text
            )

        except Exception as e:
            logger.error(
                f"Не удалось отправить сообщение в чат {chat}: {e}"
            )


async def health_check(app):

    async with httpx.AsyncClient(timeout=15) as client:

        try:
            r = await client.get(
                HEALTH_URL
            )

            if r.status_code != 200:
                await broadcast(
                    app,
                    f"{BASE_URL} недоступен! Healthcheck вернул: {r.status_code}"
                )

        except Exception as e:
            logger.error(
                f"Не удалось выполнить запрос на healthcheck: {e}"
            )


async def users_check(app):

    headers = {
        "X-Bot-Token": BOT_TOKEN
    }

    async with httpx.AsyncClient(timeout=30) as client:

        try:
            r = await client.get(
                USERS_URL,
                headers=headers
            )

            if r.status_code != 200:
                logger.error(
                    f"Ошибка API новых пользователей: {r.text}"
                )
                return

            users = r.json()

            logger.info(
                f"Ответ API новых пользователей: {users}"
            )

            if not users:
                return

            lines = [
                f"- #{u.get('id')} - {u.get('phone') or '—'} - {u.get('email') or '—'}"
                for u in users
            ]

            message = (
                    f"Найдено {len(users)} новых пользователей для {BASE_URL}:\\n"
                    + "\\n".join(lines)
            )

            await broadcast(app, message)


        except Exception as e:
            logger.error(
                f"Не удалось выполнить запрос списка новых пользователей: {e}"
            )


async def orders_check(app):

    headers = {
        "X-Bot-Token": BOT_TOKEN
    }

    async with httpx.AsyncClient(timeout=30) as client:

        try:
            r = await client.get(
                ORDERS_URL,
                headers=headers
            )

            if r.status_code != 200:
                logger.error(
                    f"Ошибка API новых заказов: {r.text}"
                )
                return

            orders = r.json()

            logger.info(
                f"Ответ API новых заказов: {orders}"
            )

            if not orders:
                return

            lines = [
                (
                    f"- #{o.get('id')} - {o.get('user') or '—'} - "
                    f"Сумма: {o.get('final_amount')}, "
                    f"Всего товаров: {o.get('items_count')}"
                )
                for o in orders
            ]

            message = (
                    f"Найдено {len(orders)} новых заказов для {BASE_URL}:\\n"
                    + "\\n".join(lines)
            )

            await broadcast(app, message)


        except Exception as e:
            logger.error(
                f"Не удалось выполнить запрос списка новых заказов: {e}"
            )


async def monitor(app):
    logger.info(
        "Монитор запущен"
    )

    while True:
        chats = load_chats()
        if len(chats) == 0:
            logger.info(
                f"Не состою ни в одном чате, сплю 5 минут..."
            )
            await asyncio.sleep(5 * 60)
            continue

        await health_check(app)
        await users_check(app)
        await orders_check(app)
        await asyncio.sleep(POLL_TIMER)


async def remember_chat(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    if not update.effective_chat:
        return

    chat = update.effective_chat

    if chat.type in ("group", "supergroup"):
        add_chat(chat.id)


async def on_start(app):
    asyncio.create_task(monitor(app))


async def telegram_error(update, context):
    logger.error(
        f"Ошибка telegram: {context.error}"
    )


def main():
    app = (
        ApplicationBuilder()
        .token(BOT_TOKEN)
        .request(HTTPXRequest(proxy=PROXY_URL))
        .post_init(on_start)
        .build()
    )

    app.add_handler(
        MessageHandler(
            filters.ALL,
            remember_chat
        )
    )

    app.add_error_handler(
        telegram_error
    )

    app.run_polling()


if __name__ == "__main__":
    main()

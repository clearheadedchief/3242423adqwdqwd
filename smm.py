# -*- coding: utf-8 -*-
from __future__ import annotations

import asyncio
import threading
import logging
from logging import Filter
import requests
import json
import os
import base64
import re
import io
import datetime
import time
import random
import subprocess
import sys
import atexit
from typing import TYPE_CHECKING, Dict, List, Tuple, Optional, Any

NAME = "AutoStars"
VERSION = "2.1"
DESCRIPTION = "Плагин для авто-продажи Stars через Fragment."
CREDITS = "@KaDerix"
UUID = "045c5be7-f6f2-4390-9cad-29199be2fdf7"
SETTINGS_PAGE = False

try:
    import matplotlib.pyplot as plt
except ImportError:
    print("Установка модуля matplotlib...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "matplotlib"])
    import matplotlib.pyplot as plt

try:
    from tonutils.client import TonapiClient
    from tonutils.wallet import WalletV4R2
except ImportError:
    print("Установка модуля tonutils...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "tonutils"])
    from tonutils.client import TonapiClient
    from tonutils.wallet import WalletV4R2


try:
    import httpx
except ImportError:
    print("Установка модуля httpx...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "httpx"])
    import httpx


try:
    from FunPayAPI.updater.events import NewOrderEvent, NewMessageEvent
    from FunPayAPI import Account, enums
    from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
    import telebot
    import FunPayAPI
except ImportError as e:
    print(f"Ошибка импорта: {e}")
    print("Установка недостающих модулей...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "pyTelegramBotAPI"])
    from FunPayAPI.updater.events import NewOrderEvent, NewMessageEvent
    from FunPayAPI import Account, enums
    from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
    import telebot
    import FunPayAPI

if TYPE_CHECKING:
    from cardinal import Cardinal

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
CONFIG_FILE = "plugins/stars_config.json"


def mask_username(username: str) -> str:
    """Маскирует username для безопасности."""
    if not username:
        return ""
    
    if len(username) <= 3:
        return username[0] + "*" * (len(username) - 1)
    
    masked = username[0]
    for i in range(1, len(username) - 1):
        if i % 2 == 0 or i == 1:
            masked += "*"
        else:
            masked += username[i]
    masked += username[-1]
    return masked


def sanitize_telegram_text(text: str) -> str:
    text = text.replace("<", "&lt;").replace(">", "&gt;")
    text = text.encode("utf-8", errors="replace").decode("utf-8", errors="replace")
    return text


default_config = {
    "API_KEY": "YOUR-API-KEY",
    "IS_TESTNET": False,
    "MNEMONIC": [
        "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", 
        "11", "12", "13", "14", "15", "16", "17", "18", "19", 
        "20", "21", "22", "23", "24"
    ],
    "ADDRESS": "YOUR-CRYPTO-ADDRESS-WALLET",
    "DESTINATION_ADDRESS": "UQCFJEP4WZ_mpdo0_kMEmsTgvrMHG7K_tWY16pQhKHwoOtFz",
    "ALLOWED_QUANTITIES": [50, 75, 100, 150, 200, 250, 300, 350, 500, 1000, 2500],
    "fragment_api": {
        "hash": "YOUR-HASH",
        "cookie": "YOUR-COOKIE",
        "url": "https://fragment.com/api",
        "subcategory_id": 2418,
    },
    "user_id": 00000000,
    "completed_order_message": """🎀 Заказ выполнен!
💗 Транзакция: {ton_viewer_url}
💗 Отправлено Stars: {quantity}
💗 Ref ID: Ref#{ref_id}

Пожалуйста, подтвердите заказ: https://funpay.com/orders/{orderID}/
""",
    "AUTO_REFUND": False,
    "SEND_SUCCESS_NOTIFICATION": True,
    "TON_RATE_API": "https://api.coingecko.com/api/v3/simple/price?ids=the-open-network&vs_currencies=rub"
}


def load_config() -> dict:
    os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
    if not os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(default_config, f, indent=4, ensure_ascii=False)
    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        config = json.load(f)
    for key in default_config:
        if key not in config:
            config[key] = default_config[key]
    if "fragment_api" not in config:
        config["fragment_api"] = default_config["fragment_api"]
    else:
        for frag_key in default_config["fragment_api"]:
            if frag_key not in config["fragment_api"]:
                config["fragment_api"][frag_key] = default_config["fragment_api"][frag_key]
    if "user_id" not in config:
        config["user_id"] = default_config["user_id"]
    if "completed_order_message" not in config:
        config["completed_order_message"] = default_config["completed_order_message"]
    if "AUTO_REFUND" not in config:
        config["AUTO_REFUND"] = default_config["AUTO_REFUND"]
    if "SEND_SUCCESS_NOTIFICATION" not in config:
        config["SEND_SUCCESS_NOTIFICATION"] = default_config["SEND_SUCCESS_NOTIFICATION"]
    if "ADDRESS" not in config:
        config["ADDRESS"] = default_config["ADDRESS"]
    if "TON_RATE_API" not in config:
        config["TON_RATE_API"] = default_config["TON_RATE_API"]
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=4, ensure_ascii=False)
    return config


config = load_config()

API_KEY = config["API_KEY"]
IS_TESTNET = config["IS_TESTNET"]
MNEMONIC: list[str] = config["MNEMONIC"]
ADDRESS = config["ADDRESS"]
DESTINATION_ADDRESS = config["DESTINATION_ADDRESS"]
ALLOWED_QUANTITIES = config["ALLOWED_QUANTITIES"]
USER_ID = config["user_id"]
COMPLETED_ORDER_MESSAGE = config["completed_order_message"]
TON_RATE_API = config["TON_RATE_API"]

logger = logging.getLogger("FPC.autostars")
logger.setLevel(logging.DEBUG)

FRAGMENT_HASH = config["fragment_api"]["hash"]
FRAGMENT_COOKIE = config["fragment_api"]["cookie"]
FRAGMENT_URL = config["fragment_api"]["url"]
SUBCATEGORY_ID = config["fragment_api"].get("subcategory_id", 2418)

url = f"{FRAGMENT_URL}?hash={FRAGMENT_HASH}"
headers = {
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "Accept-Encoding": "gzip, deflate, br, zstd",
    "Accept-Language": "ru",
    "Connection": "keep-alive",
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "Cookie": FRAGMENT_COOKIE,
    "Host": "fragment.com",
    "Origin": "https://fragment.com",
    "Referer": "https://fragment.com/stars/buy",
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Site": "same-origin",
    "User-Agent": "Mozilla/5.0 (Windows NT 6.1; Win64; x64; rv:131.0) Gecko/20010101 Firefox/131.0",
    "X-Requested-With": "XMLHttpRequest",
}


def decoder(data: str) -> bytes:
    while len(data) % 4 != 0:
        data += "="
    return base64.b64decode(data)


def decoder2(data: bytes) -> str:
    decoded_data = data.decode("latin1")
    ref_id = decoded_data.split("Ref#")[-1]
    return ref_id


def remove_at_symbol(username: str) -> str:
    if username.startswith("@"):
        return username[1:]
    return username


def generate_order_graph(date_str: str) -> io.BytesIO:
    if date_str not in stats_data:
        return None

    day_stats = stats_data[date_str]
    successful = day_stats.get("successful_transactions", 0)
    unsuccessful = day_stats.get("unsuccessful_transactions", 0)
    quantities = day_stats.get("quantities_sold", {})

    categories = list(quantities.keys())
    quantities_sold = list(quantities.values())

    fig, ax = plt.subplots(figsize=(8, 6))

    ax.bar(
        ["Успешные", "Неуспешные"],
        [successful, unsuccessful],
        color=["green", "red"],
        label="Статус заказов",
    )

    ax2 = ax.twinx()
    ax2.bar(
        categories, quantities_sold, color="blue", alpha=0.5, label="Количество Stars"
    )

    ax.set_xlabel("Типы заказов")
    ax.set_ylabel("Количество заказов")
    ax2.set_ylabel("Количество проданных Stars")

    plt.title(f"Статистика заказов и проданных Stars за {date_str}")
    fig.tight_layout()

    image_stream = io.BytesIO()
    plt.savefig(image_stream, format="png")
    image_stream.seek(0)
    plt.close(fig)

    return image_stream


def get_ton_rate() -> float:
    try:
        response = requests.get(TON_RATE_API)
        response.raise_for_status()
        data = response.json()
        return data["the-open-network"]["rub"]
    except Exception as e:
        logger.error(f"Ошибка при получении курса TON: {e}")
        return None


STATS_FILE = "plugins/stars_stats.json"


def load_stats() -> dict:
    os.makedirs(os.path.dirname(STATS_FILE), exist_ok=True)
    if not os.path.exists(STATS_FILE):
        with open(STATS_FILE, "w", encoding="utf-8") as f:
            json.dump({}, f, ensure_ascii=False)
    with open(STATS_FILE, "r", encoding="utf-8") as f:
        stats = json.load(f)
    
    for date_data in stats.values():
        if "total_profit" not in date_data:
            date_data["total_profit"] = 0.0
        if "total_revenue" not in date_data:
            date_data["total_revenue"] = 0.0
        if "total_cost" not in date_data:
            date_data["total_cost"] = 0.0
        for tx in date_data.get("transactions", []):
            if "profit" not in tx:
                tx["profit"] = 0.0
            if "revenue" not in tx:
                tx["revenue"] = 0.0
            if "cost" not in tx:
                tx["cost"] = 0.0
    return stats


def save_stats(stats_data: dict):
    with open(STATS_FILE, "w", encoding="utf-8") as f:
        json.dump(stats_data, f, indent=4, ensure_ascii=False)


stats_data = load_stats()


def send_error_with_inline_url(c, USER_ID, orderID: str, error: str):
    keyboard = InlineKeyboardMarkup(row_width=1)
    keyboard.add(
        InlineKeyboardButton(
            text="Открыть заказ FunPay", url=f"https://funpay.com/orders/{orderID}/"
        )
    )
    keyboard.add(
        InlineKeyboardButton(
            text="Вернуть заказ", callback_data=f"refund_order_{orderID}"
        )
    )

    text_message = (
        f"🔴 У вас произошла ошибка в заказе #{orderID}\n"
        f"Ошибка: {error}\n"
        "Просьба вернуть средства"
    )

    c.telegram.bot.send_message(
        USER_ID, sanitize_telegram_text(text_message), reply_markup=keyboard
    )


def update_stats(success: bool, quantity: int, amount_rub: float = None, spent_ton: float = None, ton_rate: float = None, profit: float = None):
    date_str = datetime.datetime.now().strftime("%Y-%m-%d")
    if date_str not in stats_data:
        stats_data[date_str] = {
            "successful_transactions": 0,
            "unsuccessful_transactions": 0,
            "quantities_sold": {},
            "transactions": [],
            "total_profit": 0.0,
            "total_revenue": 0.0,
            "total_cost": 0.0
        }
    if success:
        stats_data[date_str]["successful_transactions"] += 1
    else:
        stats_data[date_str]["unsuccessful_transactions"] += 1
    q_str = str(quantity)
    if q_str not in stats_data[date_str]["quantities_sold"]:
        stats_data[date_str]["quantities_sold"][q_str] = 0
    stats_data[date_str]["quantities_sold"][q_str] += 1
    now_time = datetime.datetime.now().strftime("%H:%M:%S")
    
    transaction_data = {
        "time": now_time,
        "quantity": quantity,
        "status": "success" if success else "fail",
        "profit": profit if profit is not None else 0.0
    }
    
    if success and amount_rub is not None and spent_ton is not None and ton_rate is not None and profit is not None:
        cost_rub = spent_ton * ton_rate
        transaction_data.update({
            "amount_rub": amount_rub,
            "spent_ton": spent_ton,
            "ton_rate": ton_rate,
            "revenue": amount_rub,
            "cost": cost_rub,
            "profit": profit
        })
        stats_data[date_str]["total_profit"] += profit
        stats_data[date_str]["total_revenue"] += amount_rub
        stats_data[date_str]["total_cost"] += cost_rub
    
    stats_data[date_str]["transactions"].append(transaction_data)
    save_stats(stats_data)


def get_account_info(address: str, api_token: str) -> dict:
    url = f"https://tonapi.io/v2/accounts/{address}"
    headers = {"Authorization": f"Bearer {api_token}"}
    response = requests.get(url, headers=headers)
    response.raise_for_status()
    return response.json()


async def check_wallet_balance() -> float:
    client = TonapiClient(api_key=API_KEY, is_testnet=IS_TESTNET)
    wallet, public_key, private_key, mnemonic = WalletV4R2.from_mnemonic(
        client, MNEMONIC
    )
    account_info = get_account_info(ADDRESS, API_KEY)
    raw_balance = int(account_info.get("balance", 0))
    balance_ton = raw_balance / 1e9
    return balance_ton


async def send_ton_transaction(
    amount: float, comment: str
) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    client = TonapiClient(api_key=API_KEY, is_testnet=IS_TESTNET)
    wallet, public_key, private_key, mnemonic = WalletV4R2.from_mnemonic(
        client, MNEMONIC
    )
    balance_ton = await check_wallet_balance()
    if balance_ton < amount:
        error_msg = f"Недостаточно средств на кошельке. Требуется: {amount} TON, доступно: {balance_ton} TON."
        logger.warning(error_msg)
        return None, None, error_msg

    async def send_transaction_task():
        try:
            tx_hash = await wallet.transfer(
                destination=DESTINATION_ADDRESS,
                amount=amount,
                body=comment,
            )
            logger.info(f"Успешно переведено {amount} TON! TX Hash: {tx_hash}")
            await asyncio.sleep(random.randint(2, 10))
            logger.debug(
                f"Ссылка Tonviewer: https://tonviewer.com/transaction/{tx_hash}"
            )
            ref_id = comment.split("Ref#")[-1].strip()
            return tx_hash, ref_id, None
        except Exception as e:
            error_msg = f"Ошибка при отправке транзакции: {e}"
            logger.error(error_msg)
            return None, None, error_msg

    task = asyncio.create_task(send_transaction_task())
    result = await task
    return result


async def main_async(
    username: str, quantity: int
) -> Tuple[Optional[str], Optional[str], int, float, Optional[str]]:
    if quantity not in ALLOWED_QUANTITIES:
        error_msg = f"Недопустимое количество Stars: {quantity}."
        logger.error(error_msg)
        return None, None, quantity, 0, error_msg
    clean_username = remove_at_symbol(username)
    logger.debug(f"Очистенный username: {clean_username}")
    payload_search = {
        "query": clean_username,
        "quantity": quantity,
        "method": "searchStarsRecipient",
    }
    logger.debug(f"Payload для поиска recipient: {payload_search}")
    try:
        response_search = requests.post(url, headers=headers, data=payload_search)
        response_search.raise_for_status()
        logger.debug(f"Ответ сервера (поиск recipient): {response_search.text}")
        if not response_search.text:
            error_msg = "Пустой ответ от сервера Fragment при поиске recipient."
            logger.error(error_msg)
            return None, None, quantity, 0, error_msg
        try:
            text_search = response_search.json()
        except json.JSONDecodeError as e:
            error_msg = f"Не удалось декодировать JSON: {e}. Ответ сервера: {response_search.text}"
            logger.error(error_msg)
            return None, None, quantity, 0, error_msg
        logger.debug(f"JSON поиска recipient: {text_search}")
    except requests.RequestException as e:
        error_msg = f"Ошибка при запросе поиска recipient: {e}"
        logger.error(error_msg)
        return None, None, quantity, 0, error_msg
    if text_search.get("ok") is True:
        recipient = text_search.get("found", {}).get("recipient")
        if not recipient:
            error_msg = f"Recipient не найден в ответе: {text_search}"
            logger.error(error_msg)
            return None, None, quantity, 0, error_msg
    else:
        error_detail = text_search.get(
            "error", "Неизвестная ошибка при поиске recipient."
        )
        error_msg = f"Ошибка при поиске recipient: {error_detail}"
        logger.error(error_msg)
        return None, None, quantity, 0, error_msg
    payload_init = {
        "recipient": recipient,
        "quantity": quantity,
        "method": "initBuyStarsRequest",
    }
    logger.debug(f"Payload для инициализации покупки: {payload_init}")
    try:
        response_init = requests.post(url, headers=headers, data=payload_init)
        response_init.raise_for_status()
        logger.debug(f"Ответ сервера (инициализация покупки): {response_init.text}")
        if not response_init.text:
            error_msg = "Пустой ответ от сервера Fragment при инициализации покупки."
            logger.error(error_msg)
            return None, None, quantity, 0, error_msg
        try:
            text_init = response_init.json()
        except json.JSONDecodeError as e:
            error_msg = f"Не удалось декодировать JSON: {e}. Ответ сервера: {response_init.text}"
            logger.error(error_msg)
            return None, None, quantity, 0, error_msg
        logger.debug(f"JSON инициализации покупки: {text_init}")
    except requests.RequestException as e:
        error_msg = f"Ошибка при инициализации покупки Stars: {e}"
        logger.error(error_msg)
        return None, None, quantity, 0, error_msg
    req_id = text_init.get("req_id")
    try:
        AMOUNT = float(text_init.get("amount", 0))
        logger.debug(f"Требуемая сумма: {AMOUNT} TON")
    except (TypeError, ValueError):
        AMOUNT = 0
        logger.error("Не удалось конвертировать 'amount' в float.")
    if not req_id or AMOUNT == 0:
        error_msg = f"Не удалось получить req_id или amount: {text_init}"
        logger.error(error_msg)
        return None, None, quantity, 0, error_msg
    payload_link = {
        "account": '{"address":"0:adc5b49f73e4796ecc3c290ad0d89f87fa552b515d173d5295469df9612c24a","chain":"-239","walletStateInit":"te6ccgECFgEAAwQAAgE0AQIBFP8A9KQT9LzyyAsDAFEAAAAAKamjF5hE%2BFriD8Ufe710n9USsAZBzBxLOlXNYCYDiPBRvJZXQAIBIAQFAgFIBgcE%2BPKDCNcYINMf0x%2FT%2F%2FQE0VFDuvKhUVG68qIF%2BQFUEGT5EPKj%2BAAkpMjLH1JAyx9SMMv%2FUhD0AMntVPgPAdMHIcAAn2xRkyDXSpbTB9QC%2BwDoMOAhwAHjACHAAuMAAcADkTDjDQOkyMsfEssfy%2F8SExQVAubQAdDTAyFxsJJfBOAi10nBIJJfBOAC0x8hghBwbHVnvSKCEGRzdHK9sJJfBeAD%2BkAwIPpEAcjKB8v%2FydDtRNCBAUDXIfQEMFyBAQj0Cm%2BhMbOSXwfgBdM%2FyCWCEHBsdWe6kjgw4w0DghBkc3RyupJfBuMNCAkCASAKCwB4AfoA9AQw%2BCdvIjBQCqEhvvLgUIIQcGx1Z4MesXCAGFAEywUmzxZY%2BgIZ9ADLaRfLH1Jgyz8gyYBA%2BwAGAIpQBIEBCPRZMO1E0IEBQNcgyAHPFvQAye1UAXKwjiOCEGRzdHKDHrFwgBhQBcsFUAPPFiP6AhPLassfyz%2FJgED7AJJfA%2BICASAMDQBZvSQrb2omhAgKBrkPoCGEcNQICEekk30pkQzmkD6f%2BYN4EoAbeBAUiYcVnzGEAgFYDg8AEbjJftRNDXCx%2BAA9sp37UTQgQFA1yH0BDACyMoHy%2F%2FJ0AGBAQj0Cm%2BhMYAIBIBARABmtznaiaEAga5Drhf%2FAABmvHfaiaEAQa5DrhY%2FAAG7SB%2FoA1NQi%2BQAFyMoHFcv%2FydB3dIAYyMsFywIizxZQBfoCFMtrEszMyXP7AMhAFIEBCPRR8qcCAHCBAQjXGPoA0z%2FIVCBHgQEI9FHyp4IQbm90ZXB0gBjIywXLAlAGzxZQBPoCE8tqEssfyz%2FJc%2FsAAgBsgQEI1xj6ANM%2FMFIkgQEI9Fnyp4IQZHN0cnB0gBjIywXLAlAFzxZQA%2FoCE8tqyx8Syz%2FJc%2FsAAAr0AMntVA%3D%3D"}',
        "device": '{"platform":"android","appName":"Tonkeeper","appVersion":"5.0.18","maxProtocolVersion":2,"features":["SendTransaction",{"name":"SendTransaction","maxMessages":4}]}',
        "transaction": "1",
        "id": req_id,
        "show_sender": "0",
        "method": "getBuyStarsLink",
    }
    logger.debug(f"Payload для получения ссылки на покупку: {payload_link}")
    try:
        response_link = requests.post(url, headers=headers, data=payload_link)
        response_link.raise_for_status()
        logger.debug(
            f"Ответ сервера (получение ссылки на покупку): {response_link.text}"
        )
        if not response_link.text:
            error_msg = (
                "Пустой ответ от сервера Fragment при получении ссылки на покупку."
            )
            logger.error(error_msg)
            return None, None, quantity, 0, error_msg
        try:
            text_link = response_link.json()
        except json.JSONDecodeError as e:
            error_msg = f"Не удалось декодировать JSON: {e}. Ответ сервера: {response_link.text}"
            logger.error(error_msg)
            return None, None, quantity, 0, error_msg
        logger.debug(f"JSON получения ссылки на покупку: {text_link}")
    except requests.RequestException as e:
        error_msg = f"Ошибка при получении ссылки на покупку Stars: {e}"
        logger.error(error_msg)
        return None, None, quantity, 0, error_msg
    if text_link.get("ok") is True:
        transaction_messages = text_link.get("transaction", {}).get("messages", [])
        logger.debug(f"Сообщения транзакции: {transaction_messages}")
        if not transaction_messages:
            error_msg = f"Сообщения транзакции не найдены: {text_link}"
            logger.error(error_msg)
            return None, None, quantity, 0, error_msg
        payload_transaction = transaction_messages[0].get("payload")
        logger.debug(f"Payload транзакции: {payload_transaction}")
        if not payload_transaction:
            error_msg = f"Payload сообщения транзакции не найден: {text_link}"
            logger.error(error_msg)
            return None, None, quantity, 0, error_msg
        try:
            decoded_payload = decoder(payload_transaction)
            ref_id = decoder2(data=decoded_payload)
            COMMENT = f"{quantity} Telegram Stars \n\nRef#{ref_id}"
            logger.debug(f"Комментарий для транзакции: {COMMENT}")
        except Exception as e:
            error_msg = f"Ошибка при обработке payload транзакции: {e}"
            logger.error(error_msg)
            return None, None, quantity, 0, error_msg
    else:
        error_detail = text_link.get(
            "error", "Неизвестная ошибка при получении ссылки на покупку Stars."
        )
        error_msg = f"Ошибка при получении ссылки на покупку Stars: {error_detail}"
        logger.error(error_msg)
        return None, None, quantity, 0, error_msg
    try:
        tx_hash, ref_id, error_transaction = await send_ton_transaction(AMOUNT, COMMENT)
        if error_transaction:
            return None, None, quantity, AMOUNT, error_transaction
        if not tx_hash or not ref_id:
            error_msg = "Не удалось получить данные транзакции после отправки."
            logger.error(error_msg)
            return None, None, quantity, AMOUNT, error_msg
    except Exception as e:
        error_msg = f"Исключение при отправке транзакции: {e}"
        logger.error(error_msg)
        return None, None, quantity, AMOUNT, error_msg
    return tx_hash, ref_id, quantity, AMOUNT, None


orders_info: Dict[int, List[Dict[str, Any]]] = {}


class PaymentProcessor:
    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.run_loop, daemon=True)
        self.thread.start()
        logger.debug("Поток PaymentProcessor запущен.")
        self.task_queue = asyncio.Queue()
        asyncio.run_coroutine_threadsafe(self.queue_worker(), self.loop)

    def run_loop(self):
        asyncio.set_event_loop(self.loop)
        logger.debug("Асинхронный цикл PaymentProcessor запущен.")
        self.loop.run_forever()

    def enqueue_payment(
        self,
        c: Cardinal,
        buyer_chat_id: int,
        username: str,
        stars_quantity: int,
        orderID: str,
        amount_rub: float
    ):
        task = (c, buyer_chat_id, username, stars_quantity, orderID, amount_rub)
        position_in_queue = self.task_queue.qsize() + 1
        asyncio.run_coroutine_threadsafe(self.task_queue.put(task), self.loop)
        return position_in_queue

    async def queue_worker(self):
        while True:
            task = await self.task_queue.get()
            try:
                c, buyer_chat_id, username, stars_quantity, orderID, amount_rub = task
                await self.process_payment(
                    c, buyer_chat_id, username, stars_quantity, orderID, amount_rub
                )
            except Exception as e:
                logger.error(f"[queue_worker] Ошибка при обработке задачи: {e}")
            finally:
                self.task_queue.task_done()

    async def process_payment(
        self,
        c: Cardinal,
        buyer_chat_id: int,
        username: str,
        stars_quantity: int,
        orderID: str,
        amount_rub: float
    ):
        try:
            if stars_quantity not in ALLOWED_QUANTITIES:
                logger.error(f"Недопустимое количество Stars: {stars_quantity}.")
                c.send_message(
                    buyer_chat_id,
                    sanitize_telegram_text(
                        f"❌ Недопустимое количество Stars: {stars_quantity}."
                    ),
                )
                return
            tx_hash, ref_id, quantity, spent_ton, error = await main_async(
                username, stars_quantity
            )
            if error:
                update_stats(False, stars_quantity)
                if "Не удалось декодировать JSON" in error:
                    logger.error(f"Платёж не удался для {username}: {error}")
                    user_orders = orders_info.get(buyer_chat_id, [])
                    for o in user_orders:
                        if o["orderID"] == orderID and not o.get("completed", False):
                            o["username"] = None
                            o["confirmed"] = False
                            break
                    c.send_message(
                        buyer_chat_id,
                        sanitize_telegram_text(
                            "❌ Произошла ошибка при обработке вашего заказа. "
                            "Пожалуйста, введите ваш @username снова, чтобы мы могли обработать ваш заказ."
                        ),
                    )
                    return
                if "Недостаточно средств на кошельке" in error:
                    if config["AUTO_REFUND"]:
                        c.send_message(
                            buyer_chat_id,
                            sanitize_telegram_text(
                                "❌ На кошельке владельца недостаточно средств для выполнения транзакции, "
                                "возвращаю Вам деньги и приношу извинения."
                            ),
                        )
                        c.account.refund(orderID)
                        c.telegram.bot.send_message(
                            USER_ID,
                            sanitize_telegram_text(
                                f"Вернул пользователю: {username} деньги по причине: {error}"
                            ),
                        )
                        c.update_lots_and_categories()
                        subcategory = c.account.get_subcategory(
                            FunPayAPI.types.SubCategoryTypes.COMMON, SUBCATEGORY_ID
                        )
                        my_lots = c.tg_profile.get_sorted_lots(2).get(subcategory, {})
                        for lot_id, lot in my_lots.items():
                            fields = c.account.get_lot_fields(lot_id)
                            if fields:
                                fields.active = False
                                c.account.save_lot(fields)
                                logger.debug(
                                    f"Лот {lot_id} деактивирован из-за недостатка средств."
                                )
                                message = f"❌ Лот {lot_id} деактивирован из-за недостатка средств на кошельке:\n"
                                c.telegram.bot.send_message(
                                    USER_ID, sanitize_telegram_text(message)
                                )
                    else:
                        c.send_message(
                            buyer_chat_id,
                            sanitize_telegram_text(
                                "❌ Увы все звездочки раскупили."
                                "Свяжитесь с продавцом для возврата средств."
                            ),
                        )
                        send_error_with_inline_url(c, USER_ID, orderID, error)
                        c.update_lots_and_categories()
                        subcategory = c.account.get_subcategory(
                            FunPayAPI.types.SubCategoryTypes.COMMON, SUBCATEGORY_ID
                        )
                        my_lots = c.tg_profile.get_sorted_lots(2).get(subcategory, {})
                        for lot_id, lot in my_lots.items():
                            fields = c.account.get_lot_fields(lot_id)
                            if fields:
                                fields.active = False
                                c.account.save_lot(fields)
                                logger.debug(
                                    f"Лот {lot_id} деактивирован из-за недостатка средств."
                                )
                                message = f"❌ Лот {lot_id} деактивирован из-за недостатка средств на кошельке:\n"
                                c.telegram.bot.send_message(
                                    USER_ID, sanitize_telegram_text(message)
                                )
                elif "No Telegram users found" in error:
                    c.send_message(
                        buyer_chat_id,
                        sanitize_telegram_text(
                            "❌ Ваш заказ не выполнен. Попробуйте ещё раз"
                        ),
                    )
                    if config["AUTO_REFUND"]:
                        c.account.refund(orderID)
                        c.telegram.bot.send_message(
                            USER_ID,
                            sanitize_telegram_text(
                                f"Вернул пользователю: {username} деньги по причине: {error}"
                            ),
                        )
                    else:
                        send_error_with_inline_url(c, USER_ID, orderID, error)
                else:
                    c.send_message(
                        buyer_chat_id,
                        sanitize_telegram_text(
                            "❌ Ваш заказ не выполнен. Попробуйте ещё раз"
                        ),
                    )
                    if config["AUTO_REFUND"]:
                        c.account.refund(orderID)
                        c.telegram.bot.send_message(
                            USER_ID,
                            sanitize_telegram_text(
                                f"Вернул пользователю: {username} деньги по причине: {error}"
                            ),
                        )
                    else:
                        send_error_with_inline_url(c, USER_ID, orderID, error)
                return
            found_success = False
            check_error = None
            for attempt in range(25):
                try:
                    with httpx.Client() as client:
                        rq = client.get(
                            f"https://preview.toncenter.com/api/v3/traces?msg_hash={tx_hash}&include_actions=true"
                        )
                    response_data = rq.json()

                    for trace in response_data.get("traces", []):
                        for action in trace.get("actions", []):
                            success = action.get("success", False)
                            if success:
                                logger.info(
                                    f"Транзакция с хешем {action['trace_external_hash']} успешна."
                                )
                                found_success = True
                                break
                        if found_success:
                            break

                    if found_success:
                        break
                    else:
                        logger.warning(
                            f"Попытка {attempt + 1}: транзакция не найдена или неуспешна."
                        )
                        await asyncio.sleep(5)
                except Exception as e:
                    logger.error(
                        f"Ошибка при проверке транзакции (попытка {attempt + 1}): {e}"
                    )
                    check_error = str(e)
                    await asyncio.sleep(5)
            if not found_success:
                check_error = (
                    check_error
                    or "Не удалось получить подтверждение транзакции после 15 попыток."
                )
                logger.error(check_error)
                update_stats(False, stars_quantity)
                if config["AUTO_REFUND"]:
                    if (
                        "Транзакция не найдена на TonViewer (404)" in check_error
                        or "транзакция не найдена" in check_error.lower()
                    ):
                        c.send_message(
                            buyer_chat_id,
                            sanitize_telegram_text(
                                "❌ Не удалось подтвердить статус транзакции (404). Возвращаю вам деньги. Извините за неудобства!"
                            ),
                        )
                    else:
                        c.send_message(
                            buyer_chat_id,
                            sanitize_telegram_text(
                                "❌ Не удалось подтвердить статус транзакции. Возвращаю вам деньги. Извините за неудобства!"
                            ),
                        )
                    c.account.refund(orderID)
                    if "Недостаточно средств на кошельке" in check_error:
                        c.update_lots_and_categories()
                        subcategory = c.account.get_subcategory(
                            FunPayAPI.types.SubCategoryTypes.COMMON, SUBCATEGORY_ID
                        )
                        my_lots = c.tg_profile.get_sorted_lots(2).get(subcategory, {})
                        for lot_id, lot in my_lots.items():
                            fields = c.account.get_lot_fields(lot_id)
                            if fields:
                                fields.active = False
                                c.account.save_lot(fields)
                                logger.debug(
                                    f"Лот {lot_id} деактивирован из-за недостатка средств."
                                )
                                message = f"❌ Лот {lot_id} деактивирован из-за недостатка средств на кошельке:\n"
                                c.telegram.bot.send_message(
                                    USER_ID, sanitize_telegram_text(message)
                                )
                    elif "No Telegram users found" in check_error:
                        c.telegram.bot.send_message(
                            USER_ID,
                            sanitize_telegram_text(
                                f"Вернул пользователю: {username} деньги по причине: {check_error}"
                            ),
                        )
                    else:
                        c.telegram.bot.send_message(
                            USER_ID,
                            sanitize_telegram_text(
                                f"Вернул пользователю: {username} деньги по причине: {check_error}"
                            ),
                        )
                else:
                    c.send_message(
                        buyer_chat_id,
                        sanitize_telegram_text(
                            "❌ Не удалось подтвердить статус транзакции. Свяжитесь с продавцом для возврата средств."
                        ),
                    )
                    c.telegram.bot.send_message(
                        USER_ID,
                        sanitize_telegram_text(
                            f"У вас произошла ошибка с пользователем: https://funpay.com/orders/{orderID}/\n"
                            f"Ошибка: {check_error}\nПросьба вернуть средства"
                        ),
                    )
                return

            logger.info(
                f"Платёж успешен для {username}: TX Hash: {tx_hash}, Ref ID: {ref_id}, Qty: {quantity}"
            )
            
            ton_rate = None
            for _ in range(3):
                ton_rate = get_ton_rate()
                if ton_rate is not None:
                    break
                await asyncio.sleep(1)

            profit = 0.0
            if ton_rate is not None:
                cost_rub = spent_ton * ton_rate
                profit = amount_rub - cost_rub
            
            update_stats(True, stars_quantity, amount_rub, spent_ton, ton_rate, profit)
            
            c.send_message(
                buyer_chat_id,
                sanitize_telegram_text(
                    f"""

🎀💗 Успешная транзакция!💗🎀
👤 Ваш юзер: {username}
⭐️ Количество Звёзд: {quantity}
🔑 Ref ID: Ref#{ref_id}
🔗 Чек: tonviewer.com/transaction/{tx_hash}

🟢⁡Заказ выполнен. Пожалуйста, зайдите в раздел «Покупки», выберите его в списке и нажмите кнопку «Подтвердить выполнение заказа»🟢
"""
                ),
            )
            if config.get("SEND_SUCCESS_NOTIFICATION", True):
                masked_username = mask_username(username)
                
                fragment_found_name = None
                orders = orders_info.get(buyer_chat_id, [])
                for order in orders:
                    if order["orderID"] == orderID:
                        fragment_found_name = order.get("fragment_found_name")
                        break
                
                masked_fragment_name = mask_username(fragment_found_name) if fragment_found_name else "Не определен"
                
                c.telegram.bot.send_message(
                    USER_ID,
                    sanitize_telegram_text(
                        f"""
🎀💗 Успешная транзакция!
🔗 TonViewer: https://tonviewer.com/transaction/{tx_hash}
👤 Покупатель: {masked_username}
🔍 Fragment: {masked_fragment_name}
⭐️ Количество Stars:  {quantity}
🔑 Ref ID:  Ref#{ref_id}
💸 Сумма заказа: {amount_rub} руб
💰 Прибыль: {profit:.2f} руб
🟢 Статус: Успешно
"""
                    ),
                    parse_mode="HTML",
                )
            orders = orders_info.get(buyer_chat_id, [])
            for order in orders:
                if order["orderID"] == orderID and not order.get("completed", False):
                    order["completed"] = True
                    break

        except Exception as e:
            logger.error(f"Ошибка при обработке платежа для {username}: {e}")
            try:
                c.send_message(
                    buyer_chat_id,
                    sanitize_telegram_text(
                        f"❌ Ваш заказ не выполнен. Причина: {str(e)}."
                    ),
                )
            except Exception as send_error:
                logger.error(
                    f"Не удалось отправить сообщение об ошибке пользователю {buyer_chat_id}: {send_error}"
                )


payment_processor = PaymentProcessor()


class PluginFilter(logging.Filter):
    def filter(self, record):
        return record.name == "FPC.autostars"


file_handler = logging.FileHandler("auto.log")
file_handler.setLevel(logging.DEBUG)
file_handler.addFilter(PluginFilter())
formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
file_handler.setFormatter(formatter)
logger.addHandler(file_handler)
stream_handler = logging.StreamHandler()
stream_handler.setLevel(logging.DEBUG)
stream_handler.setFormatter(formatter)
logger.addHandler(stream_handler)

LOGGER_PREFIX = "[AutoStars]"
UPDATE = """
Транзакции теперь проверяются иначе! Без парсинга, а запросом на api.
"""

RUNNING = True
chat_id = None


def handle_new_order_stars(c: Cardinal, e: NewOrderEvent, *args):
    global RUNNING, chat_id, orders_info
    if not RUNNING:
        return
    OrderID = e.order.id
    buyer_chat_id_e = e.order.buyer_id
    match = re.search(
        r"(\d+)\s*(Stars?|Звёзд|Звезд|🌟)", e.order.description, re.IGNORECASE
    )
    if match:
        stars_count = int(match.group(1))
        if stars_count not in ALLOWED_QUANTITIES:
            return
        if e.order.amount >= 1:
            total_stars = stars_count * e.order.amount
            c.send_message(
                buyer_chat_id_e,
                sanitize_telegram_text(
                    f"Вы приобрели {e.order.amount} лотов, общее количество Stars: {total_stars}."
                ),
            )
            delivery_info = f"Автовыдача {total_stars} Stars активирована."
            notification_text = f"""
💰 <b>Новый заказ:</b> <code>{e.order.description}</code>

<b>🙍‍♂️ Покупатель:</b>  <code>{e.order.buyer_username}</code>
<b>💵 Сумма:</b>  <code>{e.order.price} {e.order.currency}</code>
<b>📇 ID:</b> <code>#{e.order.id}</code>

<i>{delivery_info}</i>
"""
            try:
                buyer_chat = c.account.get_chat_by_name(e.order.buyer_username, True)
                if buyer_chat is None:
                    raise AttributeError
                buyer_chat_id = buyer_chat.id
            except AttributeError:
                return
            c.send_message(
                buyer_chat_id,
                sanitize_telegram_text(
                    f"⭐✨ Спасибо за заказ на {total_stars} Звезд! ⭐✨\n\n"
                    "1️⃣ Укажите ваш @username на который нужно перечислить звезды!\n"
                    "⭐ Без корректно установленного @username мы не сможем пополнить ваш баланс звезды! ⭐\n"
                    "Убедитесь, что он у вас задан в настройках Telegram (Настройки → Изменить профиль)!\n\n"
                ),
            )
            if buyer_chat_id not in orders_info:
                orders_info[buyer_chat_id] = []
            orders_info[buyer_chat_id].append(
                {
                    "username": None,
                    "confirmed": False,
                    "completed": False,
                    "orderID": OrderID,
                    "stars_count": total_stars,
                    "amount_rub": e.order.price
                }
            )
        else:
            c.send_message(
                buyer_chat_id_e, sanitize_telegram_text(f"Заказ на {stars_count} Stars")
            )


def handle_new_message_text(c: Cardinal, e: NewMessageEvent, *args):
    global RUNNING, chat_id, orders_info
    if not RUNNING:
        return
    buyer_chat_id = e.message.chat_id
    my_user = c.account.username
    my_id = c.account.id

    if buyer_chat_id == my_id:
        return
    if e.message.text.strip().lower().startswith("!status"):
        handle_status_command(c, e)
        return
    if e.message.author.lower() in ["funpay", my_user.lower()]:
        return
    if buyer_chat_id not in orders_info or not orders_info[buyer_chat_id]:
        return
    current_order = next(
        (
            o
            for o in reversed(orders_info[buyer_chat_id])
            if not o.get("completed", False)
        ),
        None,
    )
    if current_order is None:
        return

    if e.message.text.strip().lower().startswith("!бэк"):
        if (
            current_order.get("completed", False)
            or current_order.get("is_canceled", False)
            or current_order.get("answered", False)
        ):
            return
        c.account.refund(current_order["orderID"])
        current_order["is_canceled"] = True
        c.send_message(
            buyer_chat_id,
            sanitize_telegram_text(
                "❌ Заказ отменен, средства возвращены. Вы не можете возобновить этот заказ. Для нового заказа оформите оплату заново."
            ),
        )
        return

    if current_order.get("is_canceled", False):
        return

    if current_order["username"] is None:
        if not re.match(r"^@\w+$", e.message.text.strip()):
            c.send_message(
                e.message.chat_id,
                sanitize_telegram_text(
                    "❌ Неверный формат username. Пожалуйста, введите @username."
                ),
            )
            return
        username = e.message.text.strip()
        current_order["username"] = username
        current_order["confirmed"] = False
        fragment_found_name = None
        try:
            search_payload = {
                "query": username.replace("@", ""),
                "quantity": 50,
                "method": "searchStarsRecipient",
            }
            response_search = requests.post(url, headers=headers, data=search_payload)
            response_search.raise_for_status()
            data_search = response_search.json()
            if data_search.get("ok"):
                fragment_found_name = data_search.get("found", {}).get("name")
        except:
            pass
        current_order["fragment_found_name"] = fragment_found_name

        additional_info = (
            f"\n⁡🚀 Telegram-ник: {mask_username(fragment_found_name)}" if fragment_found_name else ""
        )
        c.send_message(
            e.message.chat_id,
            sanitize_telegram_text(
                f"⁡🚀 Username: {mask_username(username)}  {additional_info} \n\n"
                "Если информация верна ✅, введите 'Да'. Если хотите изменить никнейм, напишите 'Нет'. Для возврата средств введите '!бэк'.\nНик в блюре для того чтобы FunPay не блокировал."
            ),
        )

        return
    if current_order["username"] is not None and not current_order["confirmed"]:
        user_response = e.message.text.strip().lower()
        if user_response == "да":
            current_order["confirmed"] = True
            current_order["answered"] = True
            orderID = current_order["orderID"]
            stars_quantity = current_order.get("stars_count", 50)
            amount_rub = current_order.get("amount_rub", 0)
            position = payment_processor.enqueue_payment(
                c, buyer_chat_id, current_order["username"], stars_quantity, orderID, amount_rub
            )
            c.send_message(
                buyer_chat_id,
                sanitize_telegram_text(
                    f"✅ Ваш заказ подтверждён ✅\n"
                    f"Позиция в очереди: {position}."
                ),
            )
        elif user_response == "нет":
            current_order["answered"] = True
            current_order["username"] = None
            c.send_message(
                e.message.chat_id,
                sanitize_telegram_text("Пожалуйста, введите @username ещё раз."),
            )
        else:
            c.send_message(
                e.message.chat_id,
                sanitize_telegram_text("Пожалуйста, ответьте 'Да' или 'Нет'."),
            )


def stars_auto(c: Cardinal, e, *args):
    if isinstance(e, NewOrderEvent):
        handle_new_order_stars(c, e, *args)
    elif isinstance(e, NewMessageEvent):
        handle_new_message_text(c, e, *args)


def activate_lots(c: Cardinal, chat_id: int):
    json_path = "storage/cache/auto_stars_id.json"
    if not os.path.exists(json_path):
        logger.error(f"Файл {json_path} не найден.")
        c.send_message(
            chat_id, sanitize_telegram_text(f"❌ Файл {json_path} не найден.")
        )
        return
    try:
        with open(json_path, "r", encoding="utf-8") as file:
            lot_ids: List[int] = json.load(file)
        logger.debug(f"Загруженные ID лотов: {lot_ids}")
    except json.JSONDecodeError as e:
        logger.error(f"Ошибка декодирования JSON из файла {json_path}: {e}")
        c.send_message(
            chat_id, sanitize_telegram_text(f"❌ Ошибка декодирования JSON: {e}")
        )
        return
    except Exception as e:
        logger.error(f"Не удалось прочитать файл {json_path}: {e}")
        c.send_message(
            chat_id, sanitize_telegram_text(f"❌ Не удалось прочитать файл: {e}")
        )
        return
    if not isinstance(lot_ids, list):
        logger.error(f"Неверный формат данных в {json_path}. Ожидался список ID.")
        c.send_message(chat_id, sanitize_telegram_text("❌ Неверный формат JSON."))
        return
    activated_lots = []
    already_active = []
    not_found = []
    invalid_ids = []
    errors = []
    for lot_id in lot_ids:
        if not isinstance(lot_id, int):
            invalid_ids.append(lot_id)
            continue
        try:
            fields = c.account.get_lot_fields(lot_id)
            if fields is None:
                not_found.append(lot_id)
                continue
            if fields.active:
                already_active.append(lot_id)
                continue
            fields.active = True
            c.account.save_lot(fields)
            activated_lots.append(lot_id)
        except Exception as e:
            errors.append((lot_id, str(e)))
    report = "✅ **Активация лотов завершена.**\n\n"
    if activated_lots:
        report += f"**Активированы**: {', '.join(map(str, activated_lots))}\n"
    if already_active:
        report += f"**Уже активны**: {', '.join(map(str, already_active))}\n"
    if not_found:
        report += f"**Не найдены**: {', '.join(map(str, not_found))}\n"
    if invalid_ids:
        report += f"**Неверные ID**: {', '.join(map(str, invalid_ids))}\n"
    if errors:
        error_details = "; ".join([f"{lot_id}: {err}" for lot_id, err in errors])
        report += f"**Ошибки**: {error_details}\n"
    c.telegram.bot.send_message(chat_id, sanitize_telegram_text(report))


def deactivate_lots(c: Cardinal, chat_id: int):
    c.update_lots_and_categories()
    try:
        subcategory = c.account.get_subcategory(
            FunPayAPI.types.SubCategoryTypes.COMMON, SUBCATEGORY_ID
        )
        my_lots = c.tg_profile.get_sorted_lots(2).get(subcategory, {})
    except Exception as e:
        c.send_message(
            chat_id, sanitize_telegram_text(f"❌ Ошибка получения лотов: {e}")
        )
        return
    if not my_lots:
        c.send_message(chat_id, sanitize_telegram_text("ℹ️ Нет лотов для деактивации."))
        return
    deactivated_lots = []
    already_inactive = []
    errors = []
    not_found = []
    for lot_id, lot in my_lots.items():
        if not isinstance(lot_id, int):
            continue
        try:
            fields = c.account.get_lot_fields(lot_id)
            if fields is None:
                not_found.append(lot_id)
                continue
            if not fields.active:
                already_inactive.append(lot_id)
                continue
            fields.active = False
            c.account.save_lot(fields)
            deactivated_lots.append(lot_id)
        except Exception as e:
            errors.append((lot_id, str(e)))
    report = "✅ **Деактивация лотов завершена.**\n\n"
    if deactivated_lots:
        report += f"**Деактивированы**: {', '.join(map(str, deactivated_lots))}\n"
    if already_inactive:
        report += f"**Уже были неактивны**: {', '.join(map(str, already_inactive))}\n"
    if not_found:
        report += f"**Не найдены**: {', '.join(map(str, not_found))}\n"
    if errors:
        error_details = "; ".join([f"{lot_id}: {err}" for lot_id, err in errors])
        report += f"**Ошибки**: {error_details}\n"
    c.telegram.bot.send_message(USER_ID, sanitize_telegram_text(report))


def stars(m: types.Message, c: Cardinal):
    global RUNNING
    if RUNNING:
        c.telegram.bot.send_message(
            m.chat.id, sanitize_telegram_text("🚨 Автопродажа TG STARS уже включена.")
        )
        return
    RUNNING = True
    future = asyncio.run_coroutine_threadsafe(
        check_wallet_balance(), payment_processor.loop
    )
    try:
        balance_ton = future.result(timeout=10)
    except Exception as e:
        c.telegram.bot.send_message(
            m.chat.id,
            sanitize_telegram_text("❌ Не удалось проверить баланс кошелька."),
        )
        RUNNING = False
        return
    c.telegram.bot.send_message(
        m.chat.id,
        sanitize_telegram_text(
            f"🚀 Автопродажа TG STARS активирована. Баланс кошелька: {balance_ton} TON."
        ),
    )


def off_stars(m: types.Message, c: Cardinal):
    global RUNNING
    if not RUNNING:
        c.telegram.bot.send_message(
            m.chat.id, sanitize_telegram_text("🛑 Автопродажа TG STARS уже отключена!")
        )
        return
    RUNNING = False
    c.telegram.bot.send_message(
        m.chat.id, sanitize_telegram_text("🛑 Автопродажа TG STARS отключена.")
    )


def stars_config(c: Cardinal, m: types.Message):
    try:
        subcategory = c.account.get_subcategory(
            FunPayAPI.types.SubCategoryTypes.COMMON, SUBCATEGORY_ID
        )
        my_lots = c.tg_profile.get_sorted_lots(2).get(subcategory, {})
        active_lots = []
        for lot_id, lot in my_lots.items():
            fields = c.account.get_lot_fields(lot_id)
            if fields and fields.active:
                active_lots.append(lot_id)

        today = datetime.datetime.now().strftime("%Y-%m-%d")
        today_profit = stats_data.get(today, {}).get("total_profit", 0.0)
        
        keyboard = InlineKeyboardMarkup(row_width=2)

        if RUNNING:
            stop_button = InlineKeyboardButton(
                text="🔴 Остановить автопродажу", callback_data="stop_stars"
            )
            keyboard.add(stop_button)
        else:
            start_button = InlineKeyboardButton(
                text="🟢 Запустить автопродажу", callback_data="start_stars"
            )
            keyboard.add(start_button)

        if active_lots:
            deactivate_button = InlineKeyboardButton(
                text="💤 Деактивировать лоты", callback_data="deactivate_lots"
            )
            keyboard.add(deactivate_button)
        else:
            activate_button = InlineKeyboardButton(
                text="⚡️ Активировать лоты", callback_data="activate_lots"
            )
            keyboard.add(activate_button)

        send_log_button = InlineKeyboardButton(text="📒 Логи", callback_data="send_log")
        keyboard.add(send_log_button)

        settings_button = InlineKeyboardButton(
            text="⚙️ Доп. Настройки", callback_data="open_settings"
        )
        keyboard.add(settings_button)

        stats_button = InlineKeyboardButton(
            text="📊 Статистика", callback_data="autostars_show_stats"
        )
        keyboard.add(stats_button)

        if RUNNING:
            status_text = "🔵 Статус автопродажи: АКТИВЕН"
        else:
            status_text = "⚪️ Статус автопродажи: НЕАКТИВЕН"

        message_text = (
            "🔧 Конфигурация AutoStars\n\n"
            f"{status_text}\n"
            f"💰 Прибыль за сегодня: {today_profit:.2f} руб\n\n"
            "Выберите нужное действие:"
        )

        c.telegram.bot.send_message(
            m.chat.id, text=message_text, reply_markup=keyboard
        )
    except Exception as e:
        c.telegram.bot.send_message(
            m.chat.id, sanitize_telegram_text("❌ Произошла ошибка при проверке лотов.")
        )


def handle_status_command(c: Cardinal, e: NewMessageEvent):
    text = e.message.text.strip()
    parts = text.split(" ", 1)
    if len(parts) > 1 and parts[1].strip():
        date_str = parts[1].strip()
    else:
        date_str = datetime.datetime.now().strftime("%Y-%m-%d")

    if date_str not in stats_data:
        msg = (
            f"Статистика за {date_str} отсутствует.\n"
            "Вероятно, не было транзакций или дата указана неверно."
        )
        c.send_message(e.message.chat_id, msg)
        return

    image_stream = generate_order_graph(date_str)
    if image_stream is None:
        c.send_message(e.message.chat_id, "Статистика за эту дату отсутствует.")
        return

    c.account.send_image(e.message.chat_id, image_stream, chat_name=e.message.chat_name)


def init_commands(c: Cardinal):
    c.add_telegram_commands(
        UUID,
        [
            ("stars_config", "настройка автопродажи тг старсов", True),
        ],
    )
    c.telegram.msg_handler(lambda m: stars_config(c, m), commands=["stars_config"])

    @c.telegram.bot.callback_query_handler(
        func=lambda call: call.data
        in [
            "start_stars",
            "stop_stars",
            "activate_lots",
            "deactivate_lots",
            "send_log",
            "open_settings",
            "edit_message",
            "edit_api_key",
            "edit_hash",
            "edit_cookie",
            "edit_mnemonic",
            "cancel",
            "back_to_main",
            "toggle_refund_mode",
            "toggle_notification",
            "edit_address",
            "edit_destination_address",
            "edit_ton_api",
            "edit_user_id",
            "edit_ton_rate_api",
            "autostars_show_stats",
            "autostars_overall_stats",
            "autostars_quantities_stats",
            "autostars_profit_stats"
        ]
    )
    def handle_config_callback(call):
        global RUNNING
        data = call.data
        chat_id = call.message.chat.id
        message_id = call.message.message_id
        callback_query_id = call.id
        try:
            c.telegram.bot.answer_callback_query(callback_query_id)
        except:
            pass
        try:
            if data == "start_stars":
                future = asyncio.run_coroutine_threadsafe(
                    check_wallet_balance(), payment_processor.loop
                )
                try:
                    balance_ton = future.result(timeout=10)
                except Exception as e:
                    c.telegram.bot.send_message(
                        chat_id,
                        sanitize_telegram_text(
                            "❌ Не удалось проверить баланс кошелька."
                        ),
                    )
                    return
                RUNNING = True
                c.telegram.bot.send_message(
                    chat_id,
                    sanitize_telegram_text(
                        f"🚀 Автопродажа TG STARS активирована. Количество TON: {balance_ton}"
                    ),
                )
                keyboard = InlineKeyboardMarkup(row_width=2)
                stop_button = InlineKeyboardButton(
                    text="🔴 Остановить автопродажу", callback_data="stop_stars"
                )
                keyboard.add(stop_button)
                subcategory = c.account.get_subcategory(
                    FunPayAPI.types.SubCategoryTypes.COMMON, SUBCATEGORY_ID
                )
                my_lots = c.tg_profile.get_sorted_lots(2).get(subcategory, {})
                active_lots = [
                    lot_id
                    for lot_id, lot in my_lots.items()
                    if c.account.get_lot_fields(lot_id).active
                ]
                if active_lots:
                    deactivate_button = InlineKeyboardButton(
                        text="💤 Деактивировать лоты", callback_data="deactivate_lots"
                    )
                    keyboard.add(deactivate_button)
                else:
                    activate_button = InlineKeyboardButton(
                        text="⚡️ Активировать лоты", callback_data="activate_lots"
                    )
                    keyboard.add(activate_button)
                send_log_button = InlineKeyboardButton(
                    text="📒 Логи", callback_data="send_log"
                )
                keyboard.add(send_log_button)
                settings_button = InlineKeyboardButton(
                    text="⚙️ Доп. Настройки", callback_data="open_settings"
                )
                keyboard.add(settings_button)
                stats_button = InlineKeyboardButton(
                    text="📊 Статистика", callback_data="autostars_show_stats"
                )
                keyboard.add(stats_button)
                
                today = datetime.datetime.now().strftime("%Y-%m-%d")
                today_profit = stats_data.get(today, {}).get("total_profit", 0.0)
                
                message_text = (
                    "🔧 Конфигурация AutoStars\n\n"
                    "🔵 Статус автопродажи: АКТИВЕН\n"
                    f"💰 Прибыль за сегодня: {today_profit:.2f} руб\n\n"
                    "Выберите нужное действие:"
                )
                try:
                    c.telegram.bot.edit_message_text(
                        chat_id=chat_id,
                        message_id=message_id,
                        text=message_text,
                        reply_markup=keyboard,
                    )
                except:
                    pass

            elif data == "stop_stars":
                RUNNING = False
                c.telegram.bot.send_message(
                    chat_id,
                    sanitize_telegram_text("🛑 Автопродажа TG STARS отключена."),
                )
                keyboard = InlineKeyboardMarkup(row_width=2)
                start_button = InlineKeyboardButton(
                    text="🟢 Запустить автопродажу", callback_data="start_stars"
                )
                keyboard.add(start_button)
                subcategory = c.account.get_subcategory(
                    FunPayAPI.types.SubCategoryTypes.COMMON, SUBCATEGORY_ID
                )
                my_lots = c.tg_profile.get_sorted_lots(2).get(subcategory, {})
                active_lots = [
                    lot_id
                    for lot_id, lot in my_lots.items()
                    if c.account.get_lot_fields(lot_id).active
                ]
                if active_lots:
                    deactivate_button = InlineKeyboardButton(
                        text="💤 Деактивировать лоты", callback_data="deactivate_lots"
                    )
                    keyboard.add(deactivate_button)
                else:
                    activate_button = InlineKeyboardButton(
                        text="⚡️ Активировать лоты", callback_data="activate_lots"
                    )
                    keyboard.add(activate_button)
                send_log_button = InlineKeyboardButton(
                    text="📒 Логи", callback_data="send_log"
                )
                keyboard.add(send_log_button)
                settings_button = InlineKeyboardButton(
                    text="⚙️ Доп. Настройки", callback_data="open_settings"
                )
                keyboard.add(settings_button)
                stats_button = InlineKeyboardButton(
                    text="📊 Статистика", callback_data="autostars_show_stats"
                )
                keyboard.add(stats_button)
                
                #KaDerix
                today = datetime.datetime.now().strftime("%Y-%m-%d")
                today_profit = stats_data.get(today, {}).get("total_profit", 0.0)
                
                message_text = (
                    "🔧 Конфигурация AutoStars\n\n"
                    "⚪️ Статус автопродажи: НЕАКТИВЕН\n"
                    f"💰 Прибыль за сегодня: {today_profit:.2f} руб\n\n"
                    "Выберите нужное действие:"
                )
                try:
                    c.telegram.bot.edit_message_text(
                        chat_id=chat_id,
                        message_id=message_id,
                        text=message_text,
                        reply_markup=keyboard,
                    )
                except:
                    pass

            elif data == "activate_lots":
                activate_lots(c, chat_id)
                keyboard = InlineKeyboardMarkup(row_width=2)
                if RUNNING:
                    stop_button = InlineKeyboardButton(
                        text="🔴 Остановить автопродажу", callback_data="stop_stars"
                    )
                    keyboard.add(stop_button)
                else:
                    start_button = InlineKeyboardButton(
                        text="🟢 Запустить автопродажу", callback_data="start_stars"
                    )
                    keyboard.add(start_button)
                deactivate_button = InlineKeyboardButton(
                    text="💤 Деактивировать лоты", callback_data="deactivate_lots"
                    )
                keyboard.add(deactivate_button)
                send_log_button = InlineKeyboardButton(
                    text="📒 Логи", callback_data="send_log"
                )
                keyboard.add(send_log_button)
                settings_button = InlineKeyboardButton(
                    text="⚙️ Доп. Настройки", callback_data="open_settings"
                )
                keyboard.add(settings_button)
                stats_button = InlineKeyboardButton(
                    text="📊 Статистика", callback_data="autostars_show_stats"
                )
                keyboard.add(stats_button)
                
                today = datetime.datetime.now().strftime("%Y-%m-%d")
                today_profit = stats_data.get(today, {}).get("total_profit", 0.0)
                
                message_text = (
                    "🔧 Конфигурация AutoStars\n\n"
                    f"{'🔵 Статус автопродажи: АКТИВЕН' if RUNNING else '⚪️ Статус автопродажи: НЕАКТИВЕН'}\n"
                    f"💰 Прибыль за сегодня: {today_profit:.2f} руб\n\n"
                    "Выберите нужное действие:"
                )
                try:
                    c.telegram.bot.edit_message_text(
                        chat_id=chat_id,
                        message_id=message_id,
                        text=message_text,
                        reply_markup=keyboard,
                    )
                except:
                    pass

            elif data == "deactivate_lots":
                deactivate_lots(c, chat_id)
                keyboard = InlineKeyboardMarkup(row_width=2)
                if RUNNING:
                    stop_button = InlineKeyboardButton(
                        text="🔴 Остановить автопродажу", callback_data="stop_stars"
                    )
                    keyboard.add(stop_button)
                else:
                    start_button = InlineKeyboardButton(
                        text="🟢 Запустить автопродажу", callback_data="start_stars"
                    )
                    keyboard.add(start_button)
                activate_button = InlineKeyboardButton(
                    text="⚡️ Активировать лоты", callback_data="activate_lots"
                )
                keyboard.add(activate_button)
                send_log_button = InlineKeyboardButton(
                    text="📒 Логи", callback_data="send_log"
                )
                keyboard.add(send_log_button)
                settings_button = InlineKeyboardButton(
                    text="⚙️ Доп. Настройки", callback_data="open_settings"
                )
                keyboard.add(settings_button)
                stats_button = InlineKeyboardButton(
                    text="📊 Статистика", callback_data="autostars_show_stats"
                )
                keyboard.add(stats_button)
                
                today = datetime.datetime.now().strftime("%Y-%m-%d")
                today_profit = stats_data.get(today, {}).get("total_profit", 0.0)
                
                message_text = (
                    "🔧 Конфигурация AutoStars\n\n"
                    f"{'🔵 Статус автопродажи: АКТИВЕН' if RUNNING else '⚪️ Статус автопродажи: НЕАКТИВЕН'}\n"
                    f"💰 Прибыль за сегодня: {today_profit:.2f} руб\n\n"
                    "Выберите нужное действие:"
                )
                try:
                    c.telegram.bot.edit_message_text(
                        chat_id=chat_id,
                        message_id=message_id,
                        text=sanitize_telegram_text(message_text),
                        reply_markup=keyboard,
                    )
                except:
                    pass

            elif data == "send_log":
                log_file_path = "auto.log"
                if not os.path.exists(log_file_path):
                    c.telegram.bot.send_message(
                        chat_id, sanitize_telegram_text("❌ Файл логов не найден.")
                    )
                    return
                try:
                    with open(log_file_path, "rb") as log_file:
                        c.telegram.bot.send_document(
                            chat_id, document=log_file, caption="📄 Ваш лог AutoStars"
                        )
                except Exception as e:
                    c.telegram.bot.send_message(
                        chat_id,
                        sanitize_telegram_text(f"❌ Не удалось отправить лог: {e}"),
                    )

            elif data == "open_settings":
                keyboard = InlineKeyboardMarkup(row_width=1)
                edit_address_button = InlineKeyboardButton(
                    text="📭 Адрес кошелька (отправитель)", callback_data="edit_address"
                )
                keyboard.add(edit_address_button)
                edit_destination_button = InlineKeyboardButton(
                    text="📬 Адрес кошелька (получатель)", callback_data="edit_destination_address"
                )
                keyboard.add(edit_destination_button)
                edit_ton_api_button = InlineKeyboardButton(
                    text="🔑 TON API", callback_data="edit_ton_api"
                )
                keyboard.add(edit_ton_api_button)
                edit_ton_rate_button = InlineKeyboardButton(
                    text="📈 API курса TON", callback_data="edit_ton_rate_api"
                )
                keyboard.add(edit_ton_rate_button)
                edit_hash_button = InlineKeyboardButton(
                    text="🔑 Хэш", callback_data="edit_hash"
                )
                keyboard.add(edit_hash_button)
                edit_cookie_button = InlineKeyboardButton(
                    text="🍪 Куки", callback_data="edit_cookie"
                )
                keyboard.add(edit_cookie_button)
                edit_mnemonic_button = InlineKeyboardButton(
                    text="🔐 Слова", callback_data="edit_mnemonic"
                )
                keyboard.add(edit_mnemonic_button)
                edit_user_id_button = InlineKeyboardButton(
                    text="🆔 Telegram ID", callback_data="edit_user_id"
                )
                keyboard.add(edit_user_id_button)
                refund_mode_text = (
                    "Вручную" if config["AUTO_REFUND"] is False else "Автоматически"
                )
                toggle_refund_mode_button = InlineKeyboardButton(
                    text=f"🤖 Режим возврата: {refund_mode_text}",
                    callback_data="toggle_refund_mode",
                )
                keyboard.add(toggle_refund_mode_button)
                
                notification_status = "🔔 Вкл" if config["SEND_SUCCESS_NOTIFICATION"] else "🔕 Выкл"
                toggle_notification_button = InlineKeyboardButton(
                    text=f"Уведомления: {notification_status}",
                    callback_data="toggle_notification"
                )
                keyboard.add(toggle_notification_button)
                
                back_button = InlineKeyboardButton(
                    text="⬅️ Назад", callback_data="back_to_main"
                )
                keyboard.add(back_button)
                c.telegram.bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=message_id,
                    text=sanitize_telegram_text(
                        "⚙️ Дополнительные настройки. Выберите параметр для изменения:"
                    ),
                    reply_markup=keyboard,
                )
                
            elif data == "toggle_notification":
                config["SEND_SUCCESS_NOTIFICATION"] = not config["SEND_SUCCESS_NOTIFICATION"]
                with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                    json.dump(config, f, indent=4, ensure_ascii=False)
                
                notification_status = "🔔 Вкл" if config["SEND_SUCCESS_NOTIFICATION"] else "🔕 Выкл"
                
                keyboard = InlineKeyboardMarkup(row_width=1)
                edit_address_button = InlineKeyboardButton(
                    text="📭 Адрес кошелька (отправитель)", callback_data="edit_address"
                )
                keyboard.add(edit_address_button)
                edit_destination_button = InlineKeyboardButton(
                    text="📬 Адрес кошелька (получатель)", callback_data="edit_destination_address"
                )
                keyboard.add(edit_destination_button)
                edit_ton_api_button = InlineKeyboardButton(
                    text="🔑 TON API", callback_data="edit_ton_api"
                )
                keyboard.add(edit_ton_api_button)
                edit_ton_rate_button = InlineKeyboardButton(
                    text="📈 API курса TON", callback_data="edit_ton_rate_api"
                )
                keyboard.add(edit_ton_rate_button)
                edit_hash_button = InlineKeyboardButton(
                    text="🔑 Хэш", callback_data="edit_hash"
                )
                keyboard.add(edit_hash_button)
                edit_cookie_button = InlineKeyboardButton(
                    text="🍪 Куки", callback_data="edit_cookie"
                )
                keyboard.add(edit_cookie_button)
                edit_mnemonic_button = InlineKeyboardButton(
                    text="🔐 Слова", callback_data="edit_mnemonic"
                )
                keyboard.add(edit_mnemonic_button)
                edit_user_id_button = InlineKeyboardButton(
                    text="🆔 Telegram ID", callback_data="edit_user_id"
                )
                keyboard.add(edit_user_id_button)
                refund_mode_text = (
                    "Вручную" if config["AUTO_REFUND"] is False else "Автоматически"
                )
                toggle_refund_mode_button = InlineKeyboardButton(
                    text=f"🤖 Режим возврата: {refund_mode_text}",
                    callback_data="toggle_refund_mode",
                )
                keyboard.add(toggle_refund_mode_button)
                toggle_notification_button = InlineKeyboardButton(
                    text=f"Уведомления: {notification_status}",
                    callback_data="toggle_notification"
                )
                keyboard.add(toggle_notification_button)
                back_button = InlineKeyboardButton(
                    text="⬅️ Назад", callback_data="back_to_main"
                )
                keyboard.add(back_button)
                
                c.telegram.bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=message_id,
                    text=sanitize_telegram_text(
                        "⚙️ Дополнительные настройки. Выберите параметр для изменения:"
                    ),
                    reply_markup=keyboard
                )

            elif data == "toggle_refund_mode":
                config["AUTO_REFUND"] = not config["AUTO_REFUND"]
                with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                    json.dump(config, f, indent=4, ensure_ascii=False)
                keyboard = InlineKeyboardMarkup(row_width=1)
                edit_address_button = InlineKeyboardButton(
                    text="📭 Адрес кошелька (отправитель)", callback_data="edit_address"
                )
                keyboard.add(edit_address_button)
                edit_destination_button = InlineKeyboardButton(
                    text="📬 Адрес кошелька (получатель)", callback_data="edit_destination_address"
                )
                keyboard.add(edit_destination_button)
                edit_ton_api_button = InlineKeyboardButton(
                    text="🔑 TON API", callback_data="edit_ton_api"
                )
                keyboard.add(edit_ton_api_button)
                edit_ton_rate_button = InlineKeyboardButton(
                    text="📈 API курса TON", callback_data="edit_ton_rate_api"
                )
                keyboard.add(edit_ton_rate_button)
                edit_hash_button = InlineKeyboardButton(
                    text="🔑 Хэш", callback_data="edit_hash"
                )
                keyboard.add(edit_hash_button)
                edit_cookie_button = InlineKeyboardButton(
                    text="🍪 Куки", callback_data="edit_cookie"
                )
                keyboard.add(edit_cookie_button)
                edit_mnemonic_button = InlineKeyboardButton(
                    text="🔐 Слова", callback_data="edit_mnemonic"
                )
                keyboard.add(edit_mnemonic_button)
                edit_user_id_button = InlineKeyboardButton(
                    text="🆔 Telegram ID", callback_data="edit_user_id"
                )
                keyboard.add(edit_user_id_button)
                refund_mode_text = (
                    "Вручную" if config["AUTO_REFUND"] is False else "Автоматически"
                )
                toggle_refund_mode_button = InlineKeyboardButton(
                    text=f"🤖 Режим возврата: {refund_mode_text}",
                    callback_data="toggle_refund_mode",
                )
                keyboard.add(toggle_refund_mode_button)
                notification_status = "🔔 Вкл" if config["SEND_SUCCESS_NOTIFICATION"] else "🔕 Выкл"
                toggle_notification_button = InlineKeyboardButton(
                    text=f"Уведомления: {notification_status}",
                    callback_data="toggle_notification"
                )
                keyboard.add(toggle_notification_button)
                back_button = InlineKeyboardButton(
                    text="⬅️ Назад", callback_data="back_to_main"
                )
                keyboard.add(back_button)
                c.telegram.bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=message_id,
                    text=sanitize_telegram_text(
                        f"Режим возврата теперь: {refund_mode_text}"
                    ),
                    reply_markup=keyboard,
                )

            elif data == "edit_message":
                current_message = config.get(
                    "completed_order_message", "Текст сообщения не найден."
                )
                keyboard = InlineKeyboardMarkup(row_width=1)
                cancel_button = InlineKeyboardButton(
                    text="❌ Отмена", callback_data="cancel"
                )
                keyboard.add(cancel_button)
                message_text = (
                    f"Текущий текст сообщения:\n\n{current_message}\n\n"
                    "Доступные переменные:\n"
                    f"{'{orderID}'} - ID заказа\n"
                    f"{'{quantity}'} - количество Stars\n"
                    f"{'{ref_id}'} - ID транзакции\n"
                    f"{'{ton_viewer_url}'} - ссылка на транзакцию в TonViewer\n\n"
                    "Введите новый текст:"
                )
                c.telegram.bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=message_id,
                    text=sanitize_telegram_text(message_text),
                    reply_markup=keyboard,
                )

                def handle_new_message(m):
                    if m.text.startswith("/"):
                        c.telegram.bot.send_message(
                            chat_id,
                            sanitize_telegram_text(
                                "❌ Ввод текста отменен, так как обнаружена команда."
                            ),
                        )
                        try:
                            c.telegram.bot.delete_message(chat_id, message_id)
                        except:
                            pass
                        c.telegram.bot.remove_message_handler(handle_new_message)
                        stars_config(c, m)
                        return
                    if m.text.lower() == "отмена":
                        c.telegram.bot.send_message(
                            chat_id,
                            sanitize_telegram_text(
                                "❌ Изменение текста сообщения отменено."
                            ),
                        )
                        try:
                            c.telegram.bot.delete_message(chat_id, message_id)
                        except:
                            pass
                        c.telegram.bot.remove_message_handler(handle_new_message)
                        stars_config(c, m)
                        return
                    new_message_text = m.text
                    config["completed_order_message"] = new_message_text
                    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                        json.dump(config, f, indent=4, ensure_ascii=False)
                    c.telegram.bot.send_message(
                        chat_id,
                        sanitize_telegram_text("✅ Текст сообщения успешно обновлен."),
                    )
                    try:
                        c.telegram.bot.delete_message(chat_id, message_id)
                    except:
                        pass
                    stars_config(c, m)
                    c.telegram.bot.remove_message_handler(handle_new_message)

                c.telegram.bot.register_next_step_handler(
                    call.message, handle_new_message
                )

            elif data == "edit_mnemonic":
                current_mnemonic = " ".join(config.get("MNEMONIC", []))
                keyboard = InlineKeyboardMarkup(row_width=1)
                cancel_button = InlineKeyboardButton(
                    text="❌ Отмена", callback_data="cancel"
                )
                keyboard.add(cancel_button)
                c.telegram.bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=message_id,
                    text=sanitize_telegram_text(
                        f"Текущие фразы:\n\n{current_mnemonic}\n\nВведите новые фразы (24 слова через пробел):"
                    ),
                    reply_markup=keyboard,
                )

                def handle_new_mnemonic(m):
                    if m.text.startswith("/"):
                        c.telegram.bot.send_message(
                            chat_id,
                            sanitize_telegram_text(
                                "❌ Ввод фраз отменен, так как обнаружена команда."
                            ),
                        )
                        try:
                            c.telegram.bot.delete_message(chat_id, message_id)
                        except:
                            pass
                        c.telegram.bot.remove_message_handler(handle_new_mnemonic)
                        return
                    if m.text.lower() == "отмена":
                        c.telegram.bot.send_message(
                            chat_id,
                            sanitize_telegram_text("❌ Изменение фраз отменено."),
                        )
                        try:
                            c.telegram.bot.delete_message(chat_id, message_id)
                        except:
                            pass
                        c.telegram.bot.remove_message_handler(handle_new_mnemonic)
                        stars_config(c, m)
                        return
                    new_mnemonic = m.text.strip().split()
                    if len(new_mnemonic) != 24:
                        c.telegram.bot.send_message(
                            chat_id,
                            sanitize_telegram_text(
                                "❌ Фразы должны состоять из 24 слов."
                            ),
                        )
                        return
                    config["MNEMONIC"] = new_mnemonic
                    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                        json.dump(config, f, indent=4, ensure_ascii=False)
                    c.telegram.bot.send_message(
                        chat_id, sanitize_telegram_text("✅ Фразы успешно обновлены.")
                    )
                    try:
                        c.telegram.bot.delete_message(chat_id, message_id)
                    except:
                        pass
                    stars_config(c, m)
                    c.telegram.bot.remove_message_handler(handle_new_mnemonic)

                c.telegram.bot.register_next_step_handler(
                    call.message, handle_new_mnemonic
                )

            elif data == "edit_cookie":
                current_cookie = config.get("fragment_api", {}).get(
                    "cookie", "Cookie не найдена."
                )
                keyboard = InlineKeyboardMarkup(row_width=1)
                cancel_button = InlineKeyboardButton(
                    text="❌ Отмена", callback_data="cancel"
                )
                keyboard.add(cancel_button)
                c.telegram.bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=message_id,
                    text=sanitize_telegram_text(
                        f"Текущая cookie:\n\n{current_cookie}\n\nВведите новую cookie:"
                    ),
                    reply_markup=keyboard,
                )

                def handle_new_cookie(m):
                    if m.text.startswith("/"):
                        c.telegram.bot.send_message(
                            chat_id,
                            sanitize_telegram_text(
                                "❌ Ввод cookie отменен, так как обнаружена команда."
                            ),
                        )
                        try:
                            c.telegram.bot.delete_message(chat_id, message_id)
                        except:
                            pass
                        c.telegram.bot.remove_message_handler(handle_new_cookie)
                        return
                    if m.text.lower() == "отмена":
                        c.telegram.bot.send_message(
                            chat_id,
                            sanitize_telegram_text("❌ Изменение cookie отменено."),
                        )
                        try:
                            c.telegram.bot.delete_message(chat_id, message_id)
                        except:
                            pass
                        c.telegram.bot.remove_message_handler(handle_new_cookie)
                        stars_config(c, m)
                        return
                    new_cookie = m.text.strip()
                    if not new_cookie:
                        c.telegram.bot.send_message(
                            chat_id,
                            sanitize_telegram_text("❌ Cookie не может быть пустой."),
                        )
                        return
                    if "fragment_api" not in config:
                        config["fragment_api"] = {}
                    config["fragment_api"]["cookie"] = new_cookie
                    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                        json.dump(config, f, indent=4, ensure_ascii=False)
                    c.telegram.bot.send_message(
                        chat_id, sanitize_telegram_text("✅ Cookie успешно обновлена.")
                    )
                    try:
                        c.telegram.bot.delete_message(chat_id, message_id)
                    except:
                        pass
                    stars_config(c, m)
                    c.telegram.bot.remove_message_handler(handle_new_cookie)

                c.telegram.bot.register_next_step_handler(
                    call.message, handle_new_cookie
                )

            elif data == "edit_hash":
                current_hash = config.get("fragment_api", {}).get(
                    "hash", "Hash не найден."
                )
                keyboard = InlineKeyboardMarkup(row_width=1)
                cancel_button = InlineKeyboardButton(
                    text="❌ Отмена", callback_data="cancel"
                )
                keyboard.add(cancel_button)
                c.telegram.bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=message_id,
                    text=sanitize_telegram_text(
                        f"Текущий hash:\n\n{current_hash}\n\nВведите новый hash:"
                    ),
                    reply_markup=keyboard,
                )

                def handle_new_hash(m):
                    if m.text.startswith("/"):
                        c.telegram.bot.send_message(
                            chat_id,
                            sanitize_telegram_text(
                                "❌ Ввод hash отменен, так как обнаружена команда."
                            ),
                        )
                        try:
                            c.telegram.bot.delete_message(chat_id, message_id)
                        except:
                            pass
                        c.telegram.bot.remove_message_handler(handle_new_hash)
                        return
                    if m.text.lower() == "отмена":
                        c.telegram.bot.send_message(
                            chat_id,
                            sanitize_telegram_text("❌ Изменение hash отменено."),
                        )
                        try:
                            c.telegram.bot.delete_message(chat_id, message_id)
                        except:
                            pass
                        c.telegram.bot.remove_message_handler(handle_new_hash)
                        stars_config(c, m)
                        return
                    new_hash = m.text.strip()
                    if not new_hash:
                        c.telegram.bot.send_message(
                            chat_id,
                            sanitize_telegram_text("❌ Hash не может быть пустым."),
                        )
                        return
                    if "fragment_api" not in config:
                        config["fragment_api"] = {}
                    config["fragment_api"]["hash"] = new_hash
                    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                        json.dump(config, f, indent=4, ensure_ascii=False)
                    c.telegram.bot.send_message(
                        chat_id, sanitize_telegram_text("✅ Hash успешно обновлен.")
                    )
                    try:
                        c.telegram.bot.delete_message(chat_id, message_id)
                    except:
                        pass
                    stars_config(c, m)
                    c.telegram.bot.remove_message_handler(handle_new_hash)

                c.telegram.bot.register_next_step_handler(call.message, handle_new_hash)

            elif data == "edit_ton_api":
                current_api_key = config.get("API_KEY", "API_KEY не найден.")
                keyboard = InlineKeyboardMarkup(row_width=1)
                cancel_button = InlineKeyboardButton(
                    text="❌ Отмена", callback_data="cancel"
                )
                keyboard.add(cancel_button)
                c.telegram.bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=message_id,
                    text=sanitize_telegram_text(
                        f"Текущий API_KEY:\n\n{current_api_key}\n\nВведите новый API_KEY:"
                    ),
                    reply_markup=keyboard,
                )

                def handle_new_api_key(m):
                    if m.text.startswith("/"):
                        c.telegram.bot.send_message(
                            chat_id,
                            sanitize_telegram_text(
                                "❌ Ввод API_KEY отменен, так как обнаружена команда."
                            ),
                        )
                        try:
                            c.telegram.bot.delete_message(chat_id, message_id)
                        except:
                            pass
                        c.telegram.bot.remove_message_handler(handle_new_api_key)
                        return
                    if m.text.lower() == "отмена":
                        c.telegram.bot.send_message(
                            chat_id,
                            sanitize_telegram_text("❌ Изменение API_KEY отменено."),
                        )
                        try:
                            c.telegram.bot.delete_message(chat_id, message_id)
                        except:
                            pass
                        c.telegram.bot.remove_message_handler(handle_new_api_key)
                        stars_config(c, m)
                        return
                    new_api_key = m.text.strip()
                    if not new_api_key:
                        c.telegram.bot.send_message(
                            chat_id,
                            sanitize_telegram_text("❌ API_KEY не может быть пустым."),
                        )
                        return
                    config["API_KEY"] = new_api_key
                    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                        json.dump(config, f, indent=4, ensure_ascii=False)
                    c.telegram.bot.send_message(
                        chat_id, sanitize_telegram_text("✅ API_KEY успешно обновлен.")
                    )
                    try:
                        c.telegram.bot.delete_message(chat_id, message_id)
                    except:
                        pass
                    stars_config(c, m)
                    c.telegram.bot.remove_message_handler(handle_new_api_key)

                c.telegram.bot.register_next_step_handler(
                    call.message, handle_new_api_key
                )
                
            elif data == "edit_address":
                current_address = config.get("ADDRESS", "")
                keyboard = InlineKeyboardMarkup(row_width=1)
                cancel_button = InlineKeyboardButton(
                    text="❌ Отмена", callback_data="cancel"
                )
                keyboard.add(cancel_button)
                c.telegram.bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=message_id,
                    text=sanitize_telegram_text(
                        f"Текущий адрес кошелька (отправитель): {current_address}\nВведите новый адрес:"
                    ),
                    reply_markup=keyboard,
                )

                def handle_new_address(m):
                    if m.text.startswith("/"):
                        c.telegram.bot.send_message(
                            chat_id,
                            sanitize_telegram_text(
                                "❌ Ввод адреса отменен, так как обнаружена команда."
                            ),
                        )
                        try:
                            c.telegram.bot.delete_message(chat_id, message_id)
                        except:
                            pass
                        c.telegram.bot.remove_message_handler(handle_new_address)
                        return
                    if m.text.lower() == "отмена":
                        c.telegram.bot.send_message(
                            chat_id,
                            sanitize_telegram_text("❌ Изменение адреса отменено."),
                        )
                        try:
                            c.telegram.bot.delete_message(chat_id, message_id)
                        except:
                            pass
                        c.telegram.bot.remove_message_handler(handle_new_address)
                        stars_config(c, m)
                        return
                    new_address = m.text.strip()
                    if not new_address:
                        c.telegram.bot.send_message(
                            chat_id,
                            sanitize_telegram_text("❌ Адрес не может быть пустым."),
                        )
                        return
                    config["ADDRESS"] = new_address
                    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                        json.dump(config, f, indent=4, ensure_ascii=False)
                    c.telegram.bot.send_message(
                        chat_id, sanitize_telegram_text("✅ Адрес успешно обновлен.")
                    )
                    try:
                        c.telegram.bot.delete_message(chat_id, message_id)
                    except:
                        pass
                    stars_config(c, m)
                    c.telegram.bot.remove_message_handler(handle_new_address)

                c.telegram.bot.register_next_step_handler(call.message, handle_new_address)
                
            elif data == "edit_destination_address":
                current_dest = config.get("DESTINATION_ADDRESS", "")
                keyboard = InlineKeyboardMarkup(row_width=1)
                cancel_button = InlineKeyboardButton(
                    text="❌ Отмена", callback_data="cancel"
                )
                keyboard.add(cancel_button)
                c.telegram.bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=message_id,
                    text=sanitize_telegram_text(
                        f"Текущий адрес кошелька (получатель): {current_dest}\nВведите новый адрес:"
                    ),
                    reply_markup=keyboard,
                )

                def handle_new_destination(m):
                    if m.text.startswith("/"):
                        c.telegram.bot.send_message(
                            chat_id,
                            sanitize_telegram_text(
                                "❌ Ввод адреса отменен, так как обнаружена команда."
                            ),
                        )
                        try:
                            c.telegram.bot.delete_message(chat_id, message_id)
                        except:
                            pass
                        c.telegram.bot.remove_message_handler(handle_new_destination)
                        return
                    if m.text.lower() == "отмена":
                        c.telegram.bot.send_message(
                            chat_id,
                            sanitize_telegram_text("❌ Изменение адреса отменено."),
                        )
                        try:
                            c.telegram.bot.delete_message(chat_id, message_id)
                        except:
                            pass
                        c.telegram.bot.remove_message_handler(handle_new_destination)
                        stars_config(c, m)
                        return
                    new_dest = m.text.strip()
                    if not new_dest:
                        c.telegram.bot.send_message(
                            chat_id,
                            sanitize_telegram_text("❌ Адрес не может быть пустым."),
                        )
                        return
                    config["DESTINATION_ADDRESS"] = new_dest
                    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                        json.dump(config, f, indent=4, ensure_ascii=False)
                    c.telegram.bot.send_message(
                        chat_id, sanitize_telegram_text("✅ Адрес успешно обновлен.")
                    )
                    try:
                        c.telegram.bot.delete_message(chat_id, message_id)
                    except:
                        pass
                    stars_config(c, m)
                    c.telegram.bot.remove_message_handler(handle_new_destination)

                c.telegram.bot.register_next_step_handler(call.message, handle_new_destination)
                
            elif data == "edit_user_id":
                current_id = config.get("user_id", "")
                keyboard = InlineKeyboardMarkup(row_width=1)
                cancel_button = InlineKeyboardButton(
                    text="❌ Отмена", callback_data="cancel"
                )
                keyboard.add(cancel_button)
                c.telegram.bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=message_id,
                    text=sanitize_telegram_text(
                        f"Текущий Telegram ID: {current_id}\nВведите новый ID:"
                    ),
                    reply_markup=keyboard,
                )

                def handle_new_user_id(m):
                    try:
                        new_id = int(m.text.strip())
                    except ValueError:
                        c.telegram.bot.send_message(
                            chat_id,
                            sanitize_telegram_text("❌ ID должен быть числом!"),
                        )
                        return
                    config["user_id"] = new_id
                    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                        json.dump(config, f, indent=4, ensure_ascii=False)
                    c.telegram.bot.send_message(
                        chat_id, sanitize_telegram_text("✅ Telegram ID успешно обновлен.")
                    )
                    try:
                        c.telegram.bot.delete_message(chat_id, message_id)
                    except:
                        pass
                    stars_config(c, m)
                    c.telegram.bot.remove_message_handler(handle_new_user_id)

                c.telegram.bot.register_next_step_handler(call.message, handle_new_user_id)
                
            elif data == "edit_ton_rate_api":
                current_api = config.get("TON_RATE_API", "")
                keyboard = InlineKeyboardMarkup(row_width=1)
                cancel_button = InlineKeyboardButton(
                    text="❌ Отмена", callback_data="cancel"
                )
                keyboard.add(cancel_button)
                c.telegram.bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=message_id,
                    text=sanitize_telegram_text(
                        f"Текущий API для курса TON:\n\n{current_api}\n\nВведите новый URL API:"
                    ),
                    reply_markup=keyboard,
                )

                def handle_new_ton_rate_api(m):
                    if m.text.startswith("/"):
                        c.telegram.bot.send_message(
                            chat_id,
                            sanitize_telegram_text(
                                "❌ Ввод URL отменен, так как обнаружена команда."
                            ),
                        )
                        try:
                            c.telegram.bot.delete_message(chat_id, message_id)
                        except:
                            pass
                        c.telegram.bot.remove_message_handler(handle_new_ton_rate_api)
                        return
                    if m.text.lower() == "отмена":
                        c.telegram.bot.send_message(
                            chat_id,
                            sanitize_telegram_text("❌ Изменение URL отменено."),
                        )
                        try:
                            c.telegram.bot.delete_message(chat_id, message_id)
                        except:
                            pass
                        c.telegram.bot.remove_message_handler(handle_new_ton_rate_api)
                        stars_config(c, m)
                        return
                    new_api = m.text.strip()
                    if not new_api:
                        c.telegram.bot.send_message(
                            chat_id,
                            sanitize_telegram_text("❌ URL не может быть пустым."),
                        )
                        return
                    config["TON_RATE_API"] = new_api
                    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                        json.dump(config, f, indent=4, ensure_ascii=False)
                    c.telegram.bot.send_message(
                        chat_id, sanitize_telegram_text("✅ API курса TON успешно обновлен.")
                    )
                    try:
                        c.telegram.bot.delete_message(chat_id, message_id)
                    except:
                        pass
                    stars_config(c, m)
                    c.telegram.bot.remove_message_handler(handle_new_ton_rate_api)

                c.telegram.bot.register_next_step_handler(call.message, handle_new_ton_rate_api)
                
            elif data == "autostars_show_stats":
                keyboard = InlineKeyboardMarkup(row_width=1)
                overall_button = InlineKeyboardButton(
                    text="📈 Общая статистика", callback_data="autostars_overall_stats"
                )
                keyboard.add(overall_button)
                quantities_button = InlineKeyboardButton(
                    text="⭐ Топ количеств", callback_data="autostars_quantities_stats"
                )
                keyboard.add(quantities_button)
                profit_button = InlineKeyboardButton(
                    text="💰 Прибыль", callback_data="autostars_profit_stats"
                )
                keyboard.add(profit_button)
                back_button = InlineKeyboardButton(
                    text="⬅️ Назад", callback_data="back_to_main"
                )
                keyboard.add(back_button)
                c.telegram.bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=message_id,
                    text="📊 Меню статистики\nВыберите тип статистики:",
                    reply_markup=keyboard,
                )
                
            elif data == "autostars_overall_stats":
                total_success = 0
                total_fail = 0
                total_stars = 0
                total_profit = 0.0
                
                for date_data in stats_data.values():
                    total_success += date_data.get("successful_transactions", 0)
                    total_fail += date_data.get("unsuccessful_transactions", 0)
                    total_profit += date_data.get("total_profit", 0.0)
                    for qty, count in date_data.get("quantities_sold", {}).items():
                        total_stars += int(qty) * count
                
                response = (
                    "📊 Общая статистика продаж\n\n"
                    f"✅ Успешных транзакций: {total_success}\n"
                    f"❌ Неудачных транзакций: {total_fail}\n"
                    f"⭐ Всего продано Stars: {total_stars}\n"
                    f"💰 Общая прибыль: {total_profit:.2f} руб\n"
                )
                
                c.telegram.bot.send_message(
                    chat_id,
                    sanitize_telegram_text(response)
                )
                
            elif data == "autostars_quantities_stats":
                quantities = {}
                
                for date_data in stats_data.values():
                    for qty, count in date_data.get("quantities_sold", {}).items():
                        qty_int = int(qty)
                        quantities[qty_int] = quantities.get(qty_int, 0) + count
                
                sorted_quantities = sorted(
                    quantities.items(), 
                    key=lambda x: x[1], 
                    reverse=True
                )
                
                if not sorted_quantities:
                    c.telegram.bot.send_message(
                        chat_id,
                        "ℹ️ Нет данных о продажах."
                    )
                    return
                
                response = "⭐ Популярные количества Stars:\n\n"
                for i, (qty, count) in enumerate(sorted_quantities[:10], 1):
                    response += f"{i}. {qty} Stars: {count} продаж\n"
                
                fig, ax = plt.subplots(figsize=(10, 6))
                qties = [q[0] for q in sorted_quantities[:10]]
                counts = [q[1] for q in sorted_quantities[:10]]
                
                ax.bar(qties, counts, color='skyblue')
                ax.set_title('Топ популярных количеств Stars')
                ax.set_xlabel('Количество Stars')
                ax.set_ylabel('Количество продаж')
                ax.grid(True)
                
                buf = io.BytesIO()
                plt.savefig(buf, format='png')
                buf.seek(0)
                plt.close(fig)
                
                c.telegram.bot.send_photo(
                    chat_id,
                    buf,
                    caption=sanitize_telegram_text(response)
                )
                
            elif data == "autostars_profit_stats":
                total_profit = 0.0
                dates = []
                profits = []
                
                #Купил не у @KaDerix/@KaDerix_Shop_Bot? Все пизда твоим деньгам! p.s. Удали плагин и молись
                today = datetime.datetime.now()
                for i in range(7):
                    date = today - datetime.timedelta(days=i)
                    date_str = date.strftime("%Y-%m-%d")
                    if date_str in stats_data:
                        profit = stats_data[date_str].get("total_profit", 0.0)
                        total_profit += profit
                        dates.append(date_str)
                        profits.append(profit)
                
                dates.reverse()
                profits.reverse()
                
                fig, ax = plt.subplots(figsize=(10, 6))
                ax.plot(dates, profits, marker='o', linestyle='-', color='b')
                ax.set_title('Прибыль по дням')
                ax.set_xlabel('Дата')
                ax.set_ylabel('Прибыль (руб)')
                ax.grid(True)
                
                buf = io.BytesIO()
                plt.savefig(buf, format='png')
                buf.seek(0)
                plt.close(fig)
                
                caption = f"💰 Общая прибыль за последние 7 дней: {total_profit:.2f} руб"
                c.telegram.bot.send_photo(
                    chat_id,
                    buf,
                    caption=sanitize_telegram_text(caption)
                )

            elif data == "cancel":
                try:
                    c.telegram.bot.delete_message(chat_id, message_id)
                except:
                    pass
                c.telegram.bot.clear_step_handler_by_chat_id(chat_id)
                stars_config(c, call.message)

            elif data == "back_to_main":
                try:
                    c.telegram.bot.delete_message(chat_id, message_id)
                except:
                    pass
                c.telegram.bot.clear_step_handler_by_chat_id(chat_id)
                stars_config(c, call.message)

            else:
                c.telegram.bot.send_message(
                    chat_id, sanitize_telegram_text("❌ Неизвестная команда.")
                )
        except Exception as e:
            c.telegram.bot.send_message(
                chat_id,
                sanitize_telegram_text("❌ Произошла ошибка при обработке запроса."),
            )

    @c.telegram.bot.callback_query_handler(
        func=lambda call: call.data.startswith("refund_order_")
    )
    def refund_order_callback(call):
        order_id = call.data.replace("refund_order_", "")
        try:
            c.account.refund(order_id)
            msg = f"✅ Заказ #{order_id} возвращён покупателю."
        except Exception as e:
            msg = f"❌ Ошибка при возврате заказа #{order_id}: {e}"
        c.telegram.bot.answer_callback_query(call.id, text=msg, show_alert=True)
        c.telegram.bot.send_message(call.message.chat.id, sanitize_telegram_text(msg))


BIND_TO_PRE_INIT = [init_commands]
BIND_TO_NEW_MESSAGE = [stars_auto]
BIND_TO_NEW_ORDER = [handle_new_order_stars]
BIND_TO_DELETE = []


def shutdown():
    payment_processor.loop.call_soon_threadsafe(payment_processor.loop.stop)
    payment_processor.thread.join()


atexit.register(shutdown)

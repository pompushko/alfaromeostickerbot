import asyncio
import logging
from urllib.parse import quote

from curl_cffi import requests

logger = logging.getLogger(__name__)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(name)s - %(message)s'
)


USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 "
    "(KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)


# Общая сессия, чтобы сохранялись cookies
session = requests.Session(
    impersonate="chrome"
)


def init_bid_session():
    """
    Открываем главную страницу, чтобы получить cookies.
    """
    try:
        response = session.get(
            "https://bid.cars/",
            headers={
                "User-Agent": USER_AGENT,
                "Accept": (
                    "text/html,application/xhtml+xml,"
                    "application/xml;q=0.9,image/avif,"
                    "image/webp,*/*;q=0.8"
                ),
                "Accept-Language": "en-US,en;q=0.9",
            },
            timeout=30
        )

        logger.info(
            f"Инициализация bid.cars: HTTP {response.status_code}"
        )

    except Exception as e:
        logger.error(
            f"Ошибка инициализации bid.cars: {e}"
        )


def get_bidcars_api(url):
    """
    Запрос API поиска.
    """

    init_bid_session()

    response = session.get(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": (
                "application/json, text/plain, */*"
            ),
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": "https://bid.cars/",
            "Origin": "https://bid.cars",
            "X-Requested-With": "XMLHttpRequest",
        },
        timeout=30
    )

    return response


async def bid_img(vin):
    try:
        item = None
        encoded_vin = quote(vin, safe="")

        # Завершенные лоты доступны через отдельный архивный endpoint.
        for endpoint in (
            "https://bid.cars/app/search/request",
            "https://bid.cars/app/search/archived/request",
        ):
            search_url = (
                f"{endpoint}?search-type=typing&query={encoded_vin}"
            )
            logger.info(f"Поиск bid.cars: {search_url}")

            response = await asyncio.to_thread(
                get_bidcars_api,
                search_url
            )

            if response.status_code != 200:
                logger.error(
                    f"bid.cars API вернул HTTP {response.status_code}: "
                    f"{response.text[:500]}"
                )
                continue

            items = response.json().get("data") or []
            item = next(
                (
                    result for result in items
                    if (result.get("vin") or "").upper() == vin.upper()
                ),
                None,
            )
            if item:
                break

        if not item:
            logger.warning(
                f"Лот с точным VIN {vin} на bid.cars не найден."
            )
            return [], []

        lot = item.get("lot")
        tag = item.get("tag")

        if not lot or not tag:
            logger.warning(
                f"Для VIN {vin} нет lot/tag"
            )
            return [], []

        lot_url = (
            "https://bid.cars/ru/lot/"
            f"{lot}/{tag}"
        )

        logger.info(
            f"URL страницы лота: {lot_url}"
        )


        images = []

        # Основные картинки
        img = item.get("img", {})

        for url in img.values():
            if url:
                images.append(url)


        # Если нет обычных - большие
        if not images:
            img_large = item.get("img_large", {})

            for url in img_large.values():
                if url:
                    images.append(url)


        images = list(dict.fromkeys(images))


        if images:
            logger.info(
                f"Найдено изображений: {len(images)}"
            )

            return images, lot_url


        logger.warning(
            f"Изображения для VIN {vin} не найдены."
        )

        return [], lot_url


    except Exception as e:
        logger.error(
            f"Ошибка bid.cars для VIN {vin}: {e}"
        )

        return [], []


def download_bid_image(url):
    """
    Загрузка изображения через ту же сессию.
    """

    response = session.get(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Referer": "https://bid.cars/",
            "Accept": (
                "image/avif,image/webp,image/apng,"
                "image/svg+xml,image/*,*/*;q=0.8"
            ),
        },
        timeout=30
    )

    return response


async def save_bid_image(url, filename):
    try:
        response = await asyncio.to_thread(
            download_bid_image,
            url
        )

        if response.status_code != 200:
            logger.error(
                f"Ошибка загрузки изображения {url}: "
                f"HTTP {response.status_code}"
            )
            return False

        with open(filename, "wb") as f:
            f.write(response.content)

        logger.info(
            f"Сохранено: {filename}"
        )

        return True


    except Exception as e:
        logger.error(
            f"Ошибка сохранения {url}: {e}"
        )

        return False

import asyncio
import logging

import cloudscraper
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(name)s - %(message)s'
)

scraper = cloudscraper.create_scraper()


def get_dreambid(url):
    return scraper.get(
        url,
        timeout=30
    )


async def dreambid_img(vin):
    api_url = (
        f"https://app.dreambid.pl/api/lots/search?q={vin}"
    )

    try:
        logger.info(f"Поиск DreamBid API: {api_url}")

        api_response = await asyncio.to_thread(
            get_dreambid,
            api_url
        )

        if api_response.status_code != 200:
            logger.error(
                f"DreamBid API HTTP {api_response.status_code}"
            )
            return [], []

        data = api_response.json().get("data")

        if not data:
            logger.warning(
                f"Лот для VIN {vin} на DreamBid не найден."
            )
            return [], []

        key = data.get("key")
        slug = data.get("slug")

        if not key or not slug:
            logger.warning(
                f"Для VIN {vin} отсутствуют key или slug."
            )
            return [], []

        lot_url = (
            f"https://dreambid.pl/ru/lots/"
            f"{key}/{slug}"
        )

        logger.info(
            f"URL страницы лота: {lot_url}"
        )

        page_response = await asyncio.to_thread(
            get_dreambid,
            lot_url
        )

        if page_response.status_code != 200:
            logger.error(
                f"Страница DreamBid HTTP "
                f"{page_response.status_code}"
            )
            return [], lot_url

        soup = BeautifulSoup(
            page_response.text,
            "html.parser"
        )

        image_urls = []

        for img in soup.find_all("img"):
            src = img.get("src")

            if (
                src
                and "img.dreambid.pl" in src
            ):
                image_urls.append(src)

        # убираем дубли
        image_urls = list(dict.fromkeys(image_urls))

        if image_urls:
            logger.info(
                f"Найдено изображений DreamBid для {vin}: "
                f"{len(image_urls)}"
            )
            return image_urls, lot_url

        logger.warning(
            f"Изображения DreamBid для VIN {vin} не найдены."
        )

        return [], lot_url

    except Exception as e:
        logger.error(
            f"Ошибка DreamBid для VIN {vin}: {e}"
        )
        return [], []
from bs4 import BeautifulSoup
import cloudscraper
import asyncio
import logging
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

scraper = cloudscraper.create_scraper()


def get_auctionhistory_page(url):
    return scraper.get(
        url,
        timeout=30
    )


async def auctionhistory_img(vin):
    lot_url = f"https://auctionhistory.io/item/{vin}"

    try:
        logger.info(f"URL страницы лота: {lot_url}")

        lot_response = await asyncio.to_thread(
            get_auctionhistory_page,
            lot_url
        )

        if lot_response.status_code != 200:
            logger.error(
                f"Страница вернула HTTP код {lot_response.status_code}"
            )
            return [], None

        # AuctionHistory returns HTTP 200 for unknown VINs, redirecting them
        # to a decoded-car-vin page. Only treat a canonical /item/<VIN> page
        # as a lot.
        final_url = urlparse(lot_response.url)
        final_path = final_url.path.rstrip("/").split("/")
        is_lot_page = (
            final_url.netloc.lower() == "auctionhistory.io"
            and len(final_path) == 3
            and final_path[1] == "item"
            and final_path[2].upper() == vin.upper()
        )
        if not is_lot_page:
            logger.info(
                f"VIN {vin} не найден: переход на {lot_response.url}"
            )
            return [], None

        soup = BeautifulSoup(
            lot_response.text,
            "html.parser"
        )

        image_urls = []

        # Вариант 1: <link itemprop="image" href="...">
        for link in soup.find_all("link", {"itemprop": "image"}):
            if link.get("href"):
                image_urls.append(link["href"])

        # Вариант 2: старый вариант через img data-src
        for img in soup.find_all("img"):
            src = img.get("data-src") or img.get("src")

            if src and "auctionhistory.io" in src:
                image_urls.append(src)

        # убираем дубли
        image_urls = list(dict.fromkeys(image_urls))

        if image_urls:
            logger.info(
                f"Найдено изображений: {len(image_urls)}"
            )
            return image_urls, lot_url

        logger.warning(
            f"Изображения для VIN {vin} не найдены."
        )

        return [], lot_url

    except Exception as e:
        logger.error(
            f"Ошибка при запросе {vin}: {e}"
        )
        return [], None

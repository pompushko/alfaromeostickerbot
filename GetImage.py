from curl_cffi.requests import AsyncSession
import asyncio
import io

from Auctionhistory import auctionhistory_img
from Dreambid import dreambid_img
from Bid import bid_img, download_bid_image

import logging

logger = logging.getLogger(__name__)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(name)s -  %(message)s'
)

async def get_image(vin):
    resource_functions = {
        "auctionhistory": auctionhistory_img,
        "bid": bid_img,
        "dreambid": dreambid_img,
        }
    
    images_urls = []
    lot_url = None

    for resource_name, resource_function in resource_functions.items():
        logger.info(f"Обрабатывается ресурс: {resource_name}")
        result = await resource_function(vin)
        current_images_urls, current_lot_url = result

        # Keep a verified lot link even if a later source has no matching lot.
        if current_lot_url and not lot_url:
            lot_url = current_lot_url

        if current_images_urls:
            logger.info(f"Найдено {len(current_images_urls)} изображений на ресурсе {resource_name}.")
            images_urls.extend(current_images_urls)
            lot_url = current_lot_url or lot_url
            break  

    if not images_urls:
        logger.warning(f"Изображения для VIN {vin} не найдены ни на одном ресурсе.")
        return [], lot_url
        

    try:
        async with AsyncSession() as client:
            images = []
            for idx, img_url in enumerate(images_urls):  
                try:
                    if "bid.cars/" in img_url or "bid.car/" in img_url:
                        img_response = await asyncio.to_thread(
                            download_bid_image,
                            img_url,
                        )
                    else:
                        img_response = await client.get(
                            img_url,
                            impersonate="edge101",
                        )
                    if img_response.status_code == 200:
                        if len(img_response.content) > 0:
                            image_buffer = io.BytesIO(img_response.content)
                            image_buffer.seek(0)
                            images.append(image_buffer)
                        else:
                            logger.warning(f"Изображение пустое: {img_url}")
                    else:
                        logger.error(f"Ошибка загрузки изображения {img_url}: статус {img_response.status_code}")
                except Exception as e:
                    logger.error(f"Ошибка при обработке изображения {img_url}: {e}")

    except Exception as e:
        logger.error(f"Ошибка при запросе: {e}")
        return [], lot_url
    return images, lot_url

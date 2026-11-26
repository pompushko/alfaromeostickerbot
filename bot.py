import os 
import io
import re
import httpx
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command, ChatMemberUpdatedFilter, ADMINISTRATOR, JOIN_TRANSITION
from aiogram.types import Message, ChatMemberUpdated, BufferedInputFile
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import CopyMessage, DeleteMessage
from aiogram.types import FSInputFile
import asyncio
from random import randint
from datetime import datetime, timedelta

from GetImage import get_image
from SendPhoto import send_photos  
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from Callbacks import handle_photos_callback
from aiogram.types import CallbackQuery
from delete_vin import delete_vin

import PyPDF2

import logging

from UserRequests import UserRequests
from AsyncDbHandler import AsyncDbHandler
from message_monitor import monitor_message

# Configure logging
logger = logging.getLogger(__name__)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(name)s -  %(message)s'
)
    
TARGET_CHAT_ID = os.getenv("TARGET_CHAT_ID")
TARGET_THREAD_ID = os.getenv("TARGET_THREAD_ID")

# TARGET_CHAT_ID = -1001242244844
# TARGET_THREAD_ID = 241
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")


ALLOWED_CHATS = set()
MAX_REQUESTS_PER_DAY = int(os.getenv("MAX_REQUESTS_PER_DAY", "10"))
user_requests = UserRequests(max_requests=MAX_REQUESTS_PER_DAY)
bot = Bot(token=TOKEN)
dp = Dispatcher()
VIN_PATTERN = re.compile(r'(?:VIN\s*)?(ZA[RS][A-HJ-NPR-Z0-9]{14})', re.IGNORECASE)
EVAP_PATTERN = re.compile(r'(e|е|э)(v|в)(a|а)+(p|п)', re.IGNORECASE)
SUN_ROOF_PATTERN = re.compile(r'(п)(a|а)+(н|h)(о|о)+(р|p)(а|a)+(m|м)(а|a)+', re.IGNORECASE)
evap_messages  = {}
sun_roof_messages = {}

async def send_meme_sticker(type: str, renew_storage: dict, message: Message ) -> dict:

    thread_id = message.message_thread_id
        
    if (message.message_thread_id in renew_storage and datetime.now() > renew_storage[thread_id]["renew_time"]) or message.message_thread_id not in renew_storage:
        
        img_name = ""
        
        if type == "evap":
            img_name = str(randint(1, 2))
        else:
            img_name = "sun_roof"
                        
        meme_sticker_file = FSInputFile(f"stickers/{img_name}.jpg")
        renew_storage[thread_id] = {"renew_time": datetime.now() + timedelta(hours=1)}
        try:
            await message.answer_sticker(sticker=meme_sticker_file)
        except TelegramBadRequest as e:
            if "message to be replied not found" in str(e):
                await message.chat.send_sticker(sticker=meme_sticker_file)
            else:
                raise 
    
    return renew_storage
    


@dp.callback_query(lambda callback_query: callback_query.data.startswith("photos:"))
async def callback_router(callback_query: CallbackQuery):
    await handle_photos_callback(callback_query, bot=bot, get_image=get_image)

@dp.my_chat_member(ChatMemberUpdatedFilter(member_status_changed=JOIN_TRANSITION))
async def on_added_to_group(event: ChatMemberUpdated):
    if event.new_chat_member.status == "member":
        ALLOWED_CHATS.add(event.chat.id)
        await bot.send_message(
            event.chat.id, 
            f"Бот активирован в этой группе\nЛимит запросов на пользователя: <b>{MAX_REQUESTS_PER_DAY}</b> в сутки",
            parse_mode="HTML"
        )

@dp.message(Command("deletevin"))
async def handle_deletevin(message: Message):
    await delete_vin(message, VIN_PATTERN)

@dp.message()
async def handle_message(message: Message):
    asyncio.create_task(monitor_message(bot, message))
    if message.from_user.is_bot:
        return
    if message.content_type not in ['text', 'photo', 'document']:
        return
    # if message.chat.type in ['group', 'supergroup'] and message.chat.id in ALLOWED_CHATS:
    if message.chat.type in ['group', 'supergroup']:
        message_text = message.text or message.caption or ''
        if message_text:
            match = VIN_PATTERN.search(message_text)
            if match:
                vin = match.group(1).upper()
                user_id = message.from_user.id
                original_thread_id = message.message_thread_id
                remaining = user_requests.get_remaining_requests(user_id)
                if remaining <= 0:
                    next_reset = datetime.now() + timedelta(days=1)
                    try:
                        keyboard = InlineKeyboardMarkup()
                        keyboard.add(
                            InlineKeyboardButton(
                                text="Получить фотографии",
                                callback_data=f"photos:{vin}"
                            )
                        )                        
                        await message.reply(
                            f"Достигнут дневной лимит запросов (<b>{MAX_REQUESTS_PER_DAY}</b>). "
                            f"Следующий запрос будет доступен через <b>{next_reset.strftime('%H:%M:%S')}</b>",
                            parse_mode="HTML",
                        )
                    except TelegramBadRequest as e:
                        if "message to be replied not found" in str(e):
                            await message.chat.send_message(
                                f"Достигнут дневной лимит запросов (<b>{MAX_REQUESTS_PER_DAY}</b>). "
                                f"Следующий запрос будет доступен через <b>{next_reset.strftime('%H:%M:%S')}</b>",
                                parse_mode="HTML"
                            )
                    return
                db = AsyncDbHandler()
                msg_id_from_db = await db.GetMessageIdByVin(vin)
                bot_info = await bot.get_me()
                bot_id = bot_info.id
                if msg_id_from_db:
                     #check if message exists
                    try:
                        tmp_msg = await bot.copy_message(
                            chat_id=TARGET_CHAT_ID,
                            message_thread_id=TARGET_THREAD_ID,
                            from_chat_id=TARGET_CHAT_ID,
                            message_id=msg_id_from_db
                        )
                        await bot.delete_message(
                            chat_id=TARGET_CHAT_ID,
                            message_id=tmp_msg.message_id
                        )
                        await message.reply(
                            f"Ответ уже был отправлен сюда: https://t.me/c/{str(TARGET_CHAT_ID)[4:]}/{msg_id_from_db}"
                        )
                        return
                    except TelegramBadRequest:
                    # delete it from db if it's inaccessible for the bot    
                        await db.DeleteVin(vin)
                        msg_id_from_db = None
                if not msg_id_from_db:
                    if not user_requests.add_request(user_id):
                        await message.reply("Ошибка при обработке запроса. Попробуйте позже.")
                        return
                    url = f"https://www.alfaromeousa.com/hostd/windowsticker/getWindowStickerPdf.do?vin={vin}"
                    headers = {
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:140.0) Gecko/20100101 Firefox/140.0"
                    }
                    try:
                        async with httpx.AsyncClient(headers=headers) as client:
                            response = await client.get(url)
                            if response.status_code == 200:
                                pdf_buffer = io.BytesIO(response.content)
                                pdf_reader = PyPDF2.PdfReader(pdf_buffer)
                                text = "\n".join(
                                    page.extract_text() or ""
                                    for page in pdf_reader.pages
                                )
                                normalized_text = " ".join(text.casefold().split())
                                sticker_unavailable = (
                                    not normalized_text
                                    or "sorry, a window sticker is unavailable for this vin" in normalized_text
                                    or "we are unable to retrieve a window sticker for this vin" in normalized_text
                                )
                                price = None
                                price_text = re.search(r'TOTAL PRICE: \*\s*\$([0-9,]+)', text)
                                if price_text:
                                    price = int(price_text.group(1).replace(',', ''))
                                print(price)
                                if sticker_unavailable:
                                    user_requests.requests[user_id].pop()
                                    try:
                                        sent_msg = await bot.send_message(
                                            chat_id=TARGET_CHAT_ID,
                                            message_thread_id=TARGET_THREAD_ID,  
                                            text="Window sticker недоступен для данного VIN"
                                        )
                                    except TelegramBadRequest as e:
                                        if "message to be replied not found" in str(e):
                                           sent_msg = await  message.chat.send_message("Window sticker недоступен для данного VIN")
                                        else:
                                            raise
                                    if msg_id_from_db:
                                        await db.UpdateMessageId(vin, sent_msg.message_id)
                                    else: 
                                        await db.AddVIN(vin, sent_msg.message_id)
                                else:
                                    pdf_file = BufferedInputFile(
                                                        response.content,
                                                        filename=f"{vin}.pdf"
                                                    )
                                    try:
                                        keyboard = InlineKeyboardMarkup(
                                            inline_keyboard=[ 
                                                [
                                                    InlineKeyboardButton(
                                                        text="Найти фотографии битка", 
                                                        callback_data=f"photos:{vin}"  
                                                    )
                                                ]
                                            ]
                                        )

                                        options_level = "Непанятная"
                                        if price is not None:
                                            if price >= 50000:
                                                options_level = "Мажорная"
                                            else:
                                                options_level = "Бомж"

                                        sent_msg = await bot.send_document(
                                            chat_id=TARGET_CHAT_ID,
                                            message_thread_id=TARGET_THREAD_ID,  
                                            document=pdf_file,
                                            caption=f"Window sticker for VIN: <b>{vin}</b>\n Комплектация: <b>{options_level}</b>\nОсталось запросов сегодня: <b>{remaining-1}</b>",
                                            parse_mode="HTML",
                                            reply_markup=keyboard
                                        )
                                        await message.reply(
                                            f"Ответ отправлен сюда: https://t.me/c/{str(TARGET_CHAT_ID)[4:]}/{sent_msg.message_id}",
                                        )                                       
                                    except TelegramBadRequest as e:
                                        if "message to be replied not found" in str(e):
                                            sent_msg = await message.chat.send_document(
                                                document=pdf_file,
                                                caption=f"Window sticker for VIN: <b>{vin}</b>\nОсталось запросов сегодня: <b>{remaining-1}</b>",
                                                parse_mode="HTML",
                                                reply_markup=keyboard
                                            )
                                        else:
                                            raise
                                    if msg_id_from_db:
                                        await db.UpdateMessageId(vin, sent_msg.message_id)
                                    else:
                                        await db.AddVIN(vin, sent_msg.message_id)
                            else:
                                user_requests.requests[user_id].pop()
                                try:
                                    await message.reply("Ошибка загрузки файла")
                                except TelegramBadRequest as e:
                                    if "message to be replied not found" in str(e):
                                        await message.chat.send_message("Ошибка загрузки файла")
                                    else:
                                        raise 
                    except Exception as e:
                        user_requests.requests[user_id].pop()
                        await message.reply(f"Произошла ошибка при отправке pdf: {str(e)}")
                else:
                    try:
                        await message.reply(
                            f"Ссылка на сообщение с pdf: https://t.me/c/{str(message.chat.id)[4:]}/{msg_id_from_db}",
                        )
                    except TelegramBadRequest as e:
                        if "message to be replied not found" in str(e):
                            await message.chat.send_message(f"Ссылка на сообщение с pdf:\nhttps://t.me/{str(TARGET_CHAT_ID)[4:]}/{msg_id_from_db}")
                        else:
                            raise 

                # try:
                #     eper_client = FiatPartsClient(headers=headers, cookies=cookies)
                #     pdf_generator = FiatPartsPDFGenerator()
                #     result = await eper_client.get_full_vin_info(vin, session_id)

                #     pdf_report = BufferedInputFile(
                #                     pdf_generator.create_pdf(result),
                #                     filename=f"{vin}.pdf"
                #                 )
                #     await message.reply_document(
                #                         document=pdf_report,
                #                         caption=f"Комплектация по VIN: <b>{vin}</b>\nОсталось запросов сегодня: <b>{remaining-1}</b>",
                #                         parse_mode="HTML"
                #                     )
                    
                # except Exception as e:ss
                #     user_requests.requests[user_id].pop()
            match_evap = EVAP_PATTERN.search(message_text)
            
            
            if match_evap:
                global evap_messages
                evap_messages = await send_meme_sticker(type="evap", renew_storage=evap_messages, message=message)
            match_sun_roof = SUN_ROOF_PATTERN.search(message_text)
            if match_sun_roof:
                global sun_roof_messages
                sun_roof_messages = await send_meme_sticker(type="sun_roof", renew_storage=sun_roof_messages, message=message)
                
async def main():
    print(f"Бот запущен с лимитом {MAX_REQUESTS_PER_DAY} запросов в сутки на пользователя")
    db = AsyncDbHandler()
    await db.init_async()
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

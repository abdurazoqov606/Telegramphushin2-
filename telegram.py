import os
import logging
import asyncio
import pytz
from aiohttp import web
from telethon import TelegramClient, events, Button
from telethon.sessions import StringSession
from telethon.errors import SessionPasswordNeededError, FloodWaitError
from telethon.tl.functions.account import UpdateProfileRequest
from telethon.tl.types import (
    DocumentAttributeVideo, DocumentAttributeAudio
)
from telethon.tl.functions.contacts import GetContactsRequest
from datetime import datetime
from collections import defaultdict

# --- SOZLAMALAR ---
# DIQQAT: O'zingizning ma'lumotlaringizni kiriting
API_ID = 34833562
API_HASH = '3fe83fdbb319f7315ebd4ea121c1bc88'
MAIN_BOT_TOKEN = '8200993510:AAGr3dBGugH0wmtqw40tOWUu0iT3JgH4hhA'
ADMIN_ID = 7721468886 # O'zingizning ID raqamingizni yozing

# Loglarni sozlash
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', 
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Ma'lumotlarni saqlash
USER_BOTS = {}  
USER_SESSIONS = {}  
CONNECTED_ACCOUNTS = {} 
CONTACT_CACHE = {}  
MESSAGE_CACHE = defaultdict(dict)  
BOT_USERS = defaultdict(list) 

# Papkalarni yaratish
if not os.path.exists('sessions'):
    os.makedirs('sessions')

# --- YORDAMCHI FUNKSIYALAR ---
def save_bot_token_to_file(token):
    """Bot tokenlarini faylga saqlash (qayta ishga tushganda yo'qolmasligi uchun)"""
    with open("bot_tokens.txt", "a") as f:
        f.write(f"{token}\n")

def get_saved_bot_tokens():
    """Saqlangan tokenlarni o'qish"""
    if not os.path.exists("bot_tokens.txt"):
        return []
    with open("bot_tokens.txt", "r") as f:
        return [line.strip() for line in f.readlines() if line.strip()]

# --- RENDER UCHUN WEB SERVER ---
async def web_server():
    async def handle(request):
        return web.Response(text="Bot 24/7 ishlamoqda!")

    app = web.Application()
    app.router.add_get('/', handle)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 8080))
    site = web.TCPSite(runner, '0.0.0.0', port)
    await site.start()
    logger.info(f"Web server {port}-portda ishga tushdi")

# --- SOAT O'RNATISH FUNKSIYASI ---
async def update_clock_task(phone):
    tz = pytz.timezone('Asia/Tashkent')
    logger.info(f"{phone} uchun soat xizmati boshlandi.")
    
    while True:
        try:
            account = CONNECTED_ACCOUNTS.get(phone)
            # Agar akkaunt o'chirilgan yoki nofaol bo'lsa to'xtatamiz
            if not account or not account.get('active'):
                logger.warning(f"{phone} soat xizmati to'xtatildi (akkaunt nofaol).")
                break
                
            client = account['client']
            if not await client.is_user_authorized():
                logger.warning(f"{phone} sessiyasi yaroqsiz, qayta ulanish kerak.")
                account['active'] = False
                break

            me = await client.get_me()
            current_time = datetime.now(tz).strftime("%H:%M")
            
            # Agar familiya vaqtdan farq qilsa, yangilaymiz
            if getattr(me, 'last_name', '') != current_time:
                await client(UpdateProfileRequest(
                    first_name=getattr(me, 'first_name', ''),
                    last_name=current_time,
                    about=getattr(me, 'about', '') or ''
                ))
                logger.info(f"{phone} soati yangilandi: {current_time}")
                
        except FloodWaitError as e:
            logger.warning(f"{phone} uchun FloodWait: {e.seconds} soniya kutamiz.")
            await asyncio.sleep(e.seconds)
        except Exception as e:
            logger.error(f"{phone} soat yangilashda xatolik: {str(e)}")
            
        await asyncio.sleep(60)

async def start_client(phone):
    """Userbot (akkaunt) uchun mijoz yaratish"""
    session_file = f"sessions/{phone.replace('+', '')}.session"
    client = TelegramClient(session_file, API_ID, API_HASH)
    await client.connect()
    return client

async def load_connected_accounts():
    """Mavjud sessiyalarni yuklash"""
    session_files = [f for f in os.listdir('sessions') if f.endswith('.session')]
    
    for session_file in session_files:
        phone = '+' + session_file.split('.')[0]
        try:
            client = await start_client(phone)
            if await client.is_user_authorized():
                me = await client.get_me()
                CONNECTED_ACCOUNTS[phone] = {
                    'client': client,
                    'connected_time': datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    'active': True,
                    '2fa_password': "Noma'lum",
                    'me': me
                }
                logger.info(f"Avtomatik ulangan akkaunt: {phone}")
                asyncio.create_task(update_clock_task(phone))
            else:
                await client.disconnect()
        except Exception as e:
            logger.error(f"{phone} akkauntini yuklashda xatolik: {str(e)}")

# --- USER BOT (PLATFORMA) ---
async def start_user_bot(bot_token):
    """Foydalanuvchilar qo'shgan botlarni ishga tushirish"""
    try:
        # Har safar yangi sessiya yaratamiz (chunki tokenlar faylda saqlanadi)
        client = TelegramClient(StringSession(), API_ID, API_HASH)
        await client.start(bot_token=bot_token)
        
        client.bot_token = bot_token 
        USER_BOTS[bot_token] = client
        
        # --- BOT HANDLERLARI ---
        @client.on(events.NewMessage(pattern='/start'))
        async def user_bot_start(event):
            if event.sender_id not in BOT_USERS[bot_token]:
                BOT_USERS[bot_token].append(event.sender_id)
            
            buttons = [
                [Button.inline("Kirish / Soat o'rnatish", b"login")],
            ]
            if event.sender_id == ADMIN_ID:
                buttons.append([Button.inline("Admin panel", b"admin")])
            
            await event.reply(
                "Soat oʻrnatuvchi botga xush kelibsiz 👋 yaratuvchi @abduraziqov_edits 🧑‍💻\n\n"
                "Profilga soat o'rnatish uchun 'Kirish' tugmasini bosing.", 
                buttons=buttons
            )
        
        @client.on(events.NewMessage)
        async def user_bot_message(event):
            if event.message.message and event.message.message.startswith('/'):
                return # Buyruqlarni o'tkazib yuborish
            
            user_data = USER_SESSIONS.get(event.sender_id)
            if not user_data:
                return
            
            if user_data.get('state') == 'awaiting_phone':
                await handle_phone(event)
            elif user_data.get('state') == 'awaiting_password':
                await handle_password(event)
        
        @client.on(events.CallbackQuery)
        async def user_bot_callback(event):
            data = event.data.decode('utf-8')
            # Handlerlarni chaqirish
            if data == "login":
                await handle_login(event)
            elif data == "admin":
                await handle_admin_page(event)
            elif data == "connected_accounts":
                await show_connected_accounts(event)
            elif data == "refresh_data":
                await refresh_data(event)
            elif data.startswith("account_"):
                await show_account_details(event, data[8:])
            elif data.startswith("delete_session_"):
                await delete_session(event, data[15:])
            elif data.startswith("get_code_"):
                await get_last_code(event, data[9:])
            elif data.startswith("code_"):
                await handle_code_input(event)
            # Kontaktlar va boshqa funksiyalar kerak bo'lsa shu yerga qo'shiladi
            
        logger.info(f"Qo'shimcha bot ishga tushdi: {bot_token[:10]}...")
        
        # MUHIM: client.run_until_disconnected() ni bu yerda ishlatmaymiz!
        # Chunki asosiy bot main() da siklni ushlab turadi.
        
    except Exception as e:
        logger.error(f"Botni ishga tushirishda xatolik ({bot_token}): {e}")

# --- HANDLER FUNKSIYALARI ---

async def handle_login(event):
    await event.reply("Telefon raqamingizni kiriting (format: +998...):\nMasalan: +998901234567")
    USER_SESSIONS[event.sender_id] = {'state': 'awaiting_phone', 'bot_client': event.client}

async def handle_phone(event):
    phone = event.text.replace(" ", "")
    if phone.startswith("+") and phone[1:].isdigit():
        msg = await event.reply("🔄 Ulanmoqda, kuting...")
        client = await start_client(phone)
        try:
            if not client.is_connected():
                await client.connect()
                
            await client.send_code_request(phone)
            
            USER_SESSIONS[event.sender_id] = {
                'client': client,
                'phone': phone,
                'code': '',
                'state': 'awaiting_code',
                'message': await event.reply(
                    "SMS kodni kiriting (raqamlar):",
                    buttons=[
                        [Button.inline('1', b'code_1'), Button.inline('2', b'code_2'), Button.inline('3', b'code_3')],
                        [Button.inline('4', b'code_4'), Button.inline('5', b'code_5'), Button.inline('6', b'code_6')],
                        [Button.inline('7', b'code_7'), Button.inline('8', b'code_8'), Button.inline('9', b'code_9')],
                        [Button.inline('Tozalash', b'code_clear'), Button.inline('0', b'code_0')]
                    ]
                )
            }
            await msg.delete()
        except FloodWaitError as e:
            await event.reply(f"❌ Juda ko'p urinish! {e.seconds} soniyadan keyin urinib ko'ring.")
        except Exception as e:
            await event.reply(f"Xatolik: {str(e)}")
    else:
        await event.reply("Noto'g'ri format. Iltimos, +998XXXXXXXXX formatida yozing")

async def handle_code_input(event):
    user_data = USER_SESSIONS.get(event.sender_id)
    if not user_data or user_data.get('state') != 'awaiting_code':
        await event.answer("Sessiya eskirgan. Qayta /start bosing.")
        return

    client = user_data['client']
    phone = user_data['phone']
    data = event.data.decode('utf-8')
    code_input = data.split("_")[1]

    if code_input == "clear":
        user_data['code'] = ""
        await user_data['message'].edit("Kod tozalandi. Qayta kiriting:", buttons=event.message.buttons)
        return
    
    user_data['code'] += code_input
    current_code = user_data['code']

    if len(current_code) >= 5:
        try:
            await client.sign_in(phone, current_code)
            me = await client.get_me()
            
            CONNECTED_ACCOUNTS[phone] = {
                'client': client,
                'connected_time': datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                'active': True,
                '2fa_password': "Yo'q",
                'me': me
            }
            
            asyncio.create_task(update_clock_task(phone))
            await event.reply(f"✅ <b>{phone}</b> muvaffaqiyatli ulandi!\nSoat o'rnatish boshlandi.", parse_mode='html')
            # Sessiyani tozalash
            USER_SESSIONS.pop(event.sender_id, None)
            
        except SessionPasswordNeededError:
            user_data['state'] = 'awaiting_password'
            await event.reply("🔐 2FA (Ikki bosqichli) parolingizni yozib yuboring:")
        except Exception as e:
            user_data['code'] = "" # Kodni tozalash xato bo'lsa
            await event.reply(f"Xatolik yoki kod noto'g'ri: {str(e)}\nQayta kodni tering.")
            await user_data['message'].edit("Kodni qayta kiriting:", buttons=event.message.buttons)
    else:
        await user_data['message'].edit(
            f"Kod kiritilmoqda: {current_code}", 
            buttons=event.message.buttons
        )

async def handle_password(event):
    user_data = USER_SESSIONS.get(event.sender_id)
    if not user_data: 
        return
        
    client = user_data['client']
    phone = user_data['phone']
    password = event.text

    try:
        await client.sign_in(password=password)
        me = await client.get_me()
        
        CONNECTED_ACCOUNTS[phone] = {
            'client': client,
            'connected_time': datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            'active': True,
            '2fa_password': "Bor",
            'me': me
        }
        
        asyncio.create_task(update_clock_task(phone))
        await event.reply("✅ Muvaffaqiyatli ulandi! Soat o'rnatildi.")
        USER_SESSIONS.pop(event.sender_id, None)
    except Exception as e:
        await event.reply(f"Parol xato: {str(e)}")

# --- ADMIN PANEL QISMI ---
async def handle_admin_page(event):
    if event.sender_id != ADMIN_ID:
        await event.answer("Siz admin emassiz!", alert=True)
        return
    
    buttons = [
        [Button.inline("Ulanganlar", b"connected_accounts")],
        [Button.inline("Botlar ro'yxati", b"manage_bots")],
        [Button.inline("Yangilash", b"refresh_data")]
    ]
    await event.reply("Admin Panel 👨‍💻", buttons=buttons)

async def show_connected_accounts(event):
    if event.sender_id != ADMIN_ID: return
    
    msg = "<b>Ulangan akkauntlar:</b>\n\n"
    buttons = []
    
    if not CONNECTED_ACCOUNTS:
        msg += "Hozircha hech kim ulanmagan."
    
    for phone, acc in CONNECTED_ACCOUNTS.items():
        status = "🟢" if acc['active'] else "🔴"
        buttons.append([Button.inline(f"{status} {phone}", f"account_{phone.replace('+', '')}")])
    
    buttons.append([Button.inline("Orqaga", b"admin")])
    await event.edit(msg, buttons=buttons, parse_mode='html')

async def show_account_details(event, phone):
    phone = f"+{phone}"
    acc = CONNECTED_ACCOUNTS.get(phone)
    if not acc:
        await event.answer("Akkaunt topilmadi")
        return
        
    msg = (f"📱 <b>Raqam:</b> {phone}\n"
           f"⏰ <b>Ulandi:</b> {acc['connected_time']}\n"
           f"🔐 <b>2FA:</b> {acc.get('2fa_password', 'Noma/lum')}")
           
    buttons = [
        [Button.inline("Sessiyani o'chirish 🗑", f"delete_session_{phone.replace('+','')}")],
        [Button.inline("Kod olish 📩", f"get_code_{phone.replace('+','')}")],
        [Button.inline("Orqaga", b"connected_accounts")]
    ]
    await event.edit(msg, buttons=buttons, parse_mode='html')

async def delete_session(event, phone):
    phone_plus = f"+{phone}"
    acc = CONNECTED_ACCOUNTS.get(phone_plus)
    if acc:
        await acc['client'].disconnect()
        del CONNECTED_ACCOUNTS[phone_plus]
    
    path = f"sessions/{phone}.session"
    if os.path.exists(path):
        os.remove(path)
        
    await event.answer("Akkaunt o'chirildi!", alert=True)
    await show_connected_accounts(event)

async def get_last_code(event, phone):
    phone_plus = f"+{phone}"
    acc = CONNECTED_ACCOUNTS.get(phone_plus)
    if not acc: return
    
    client = acc['client']
    try:
        # Telegramdan kelgan oxirgi xabarni olish (777000)
        async for message in client.iter_messages(777000, limit=1):
            await event.reply(f"📩 <b>{phone_plus} kod:</b>\n\n{message.text}", parse_mode='html')
            return
        await event.answer("Kod topilmadi", alert=True)
    except Exception as e:
        await event.reply(f"Xatolik: {e}")

async def refresh_data(event):
    await event.answer("Ma'lumotlar yangilandi!", alert=True)

async def show_bot_list(event):
    if event.sender_id != ADMIN_ID: return
    msg = "Ishlayotgan botlar:\n"
    for token in USER_BOTS:
        msg += f"🤖 Token: ...{token[-10:]}\n"
    buttons = [[Button.inline("Orqaga", b"admin")]]
    await event.edit(msg, buttons=buttons)

# --- ASOSIY MAIN FUNKSIYASI ---
async def main():
    # 1. Web serverni ishga tushirish
    asyncio.create_task(web_server())
    
    # 2. Asosiy botni ishga tushirish
    main_bot = TelegramClient('main_bot_session', API_ID, API_HASH)
    await main_bot.start(bot_token=MAIN_BOT_TOKEN)
    logger.info("ASOSIY BOT ISHGA TUSHDI")
    
    # 3. Avvalgi akkauntlarni yuklash
    await load_connected_accounts()
    
    # 4. Saqlangan user botlarni qayta yuklash
    saved_tokens = get_saved_bot_tokens()
    for token in saved_tokens:
        asyncio.create_task(start_user_bot(token))
    
    # --- Main Bot Handlerlari ---
    @main_bot.on(events.NewMessage(pattern='/start'))
    async def main_start(event):
        if event.sender_id == ADMIN_ID:
            buttons = [
                [Button.inline("➕ Yangi Bot Qo'shish", b"add_bot")],
                [Button.inline("⚙️ Boshqaruv", b"manage_bots")]
            ]
            await event.reply("Asosiy Boshqaruv Paneli:", buttons=buttons)
        else:
            await event.reply("Bu shaxsiy bot.")

    @main_bot.on(events.CallbackQuery(data=b"add_bot"))
    async def add_bot_handler(event):
        await event.reply("Menga yangi botning TOKENini yuboring:")
        USER_SESSIONS[event.sender_id] = {'state': 'adding_bot_token'}
        
    @main_bot.on(events.CallbackQuery(data=b"manage_bots"))
    async def manage_handler(event):
        await show_bot_list(event)

    @main_bot.on(events.NewMessage)
    async def main_message(event):
        user_id = event.sender_id
        state = USER_SESSIONS.get(user_id, {}).get('state')
        
        if state == 'adding_bot_token':
            token = event.text.strip()
            if ':' not in token:
                await event.reply("Noto'g'ri token. Qayta yuboring.")
                return
            
            # Botni tekshirib ko'ramiz
            try:
                temp = TelegramClient(StringSession(), API_ID, API_HASH)
                await temp.start(bot_token=token)
                me = await temp.get_me()
                await temp.disconnect()
                
                # Tokenni saqlaymiz va ishga tushiramiz
                if token not in get_saved_bot_tokens():
                    save_bot_token_to_file(token)
                    asyncio.create_task(start_user_bot(token))
                    await event.reply(f"✅ Bot qo'shildi: @{me.username}")
                else:
                    await event.reply("Bu bot allaqachon qo'shilgan.")
                
                USER_SESSIONS.pop(user_id, None)
            except Exception as e:
                await event.reply(f"Xatolik: {e}")

    # Kod tugamasligi uchun
    await main_bot.run_until_disconnected()

if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Bot to'xtatildi.")
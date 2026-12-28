import os, sqlite3, secrets, threading
import telebot
from telebot import types

TOKEN = os.environ["BOT_TOKEN"]
ADMIN = int(os.environ["ADMIN_ID"])
bot = telebot.TeleBot(TOKEN)
lock = threading.RLock()
flows = {}
PACKS = {50:50, 100:100, 250:250, 500:500, 1000:1000}

def db():
    con = sqlite3.connect("kub.db", timeout=30)
    con.execute("CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,nick TEXT,balance INTEGER DEFAULT 100)")
    con.execute("CREATE TABLE IF NOT EXISTS tickets(msg_id INTEGER PRIMARY KEY,user_id INTEGER,kind TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS links(user_id INTEGER PRIMARY KEY,code TEXT UNIQUE,game_id TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS payments(charge_id TEXT PRIMARY KEY,user_id INTEGER,stars INTEGER,coins INTEGER)")
    con.commit()
    return con

def user(uid):
    with db() as con:
        return con.execute("SELECT nick,balance FROM users WHERE id=?", (uid,)).fetchone()

def menu(uid):
    k=types.ReplyKeyboardMarkup(resize_keyboard=True)
    k.row("👤 Профіль","💰 Баланс")
    k.row("⭐ Донат","✉️ Зв’язок з адміном")
    k.row("📋 Заявки","🐞 Повідомити про баг")
    k.row("🔗 Прив’язати акаунт")
    if uid==ADMIN: k.row("🛡️ Адмінка")
    return k

@bot.message_handler(commands=["start"])
def start(m):
    uid=m.from_user.id
    if user(uid):
        bot.send_message(m.chat.id,"Вітаю в Kub Online!",reply_markup=menu(uid))
    else:
        flows[uid]="registration"
        bot.send_message(m.chat.id,"Вітаю в Kub Online! Напиши свій ігровий нік (2–20 символів).")

@bot.message_handler(commands=["id"])
def myid(m):
    bot.reply_to(m,str(m.from_user.id))

@bot.message_handler(commands=["give"])
def give(m):
    if m.from_user.id!=ADMIN: return
    try:
        _, uid, amount=m.text.split()
        amount=int(amount)
        if amount<=0: raise ValueError()
        with db() as con:
            cur=con.execute("UPDATE users SET balance=balance+? WHERE id=?",(amount,int(uid)))
        bot.reply_to(m,"Монети видано." if cur.rowcount else "Гравця не знайдено.")
    except (ValueError,TypeError):
        bot.reply_to(m,"Формат: /give ID сума")

@bot.message_handler(content_types=["text"])
def main(m):
    uid=m.from_user.id
    if m.chat.type!="private": return
    if uid==ADMIN and m.reply_to_message:
        with db() as con:
            t=con.execute("SELECT user_id FROM tickets WHERE msg_id=?",(m.reply_to_message.message_id,)).fetchone()
        if t:
            bot.send_message(t[0],"📩 Відповідь адміністрації Kub Online:\n"+m.text)
            bot.reply_to(m,"Відповідь надіслано.")
            return
    if flows.get(uid)=="registration":
        nick=m.text.strip()
        if not 2<=len(nick)<=20:
            bot.reply_to(m,"Нік має містити 2–20 символів."); return
        with db() as con:
            con.execute("INSERT OR IGNORE INTO users(id,nick) VALUES(?,?)",(uid,nick))
        flows.pop(uid,None)
        bot.send_message(uid,"Реєстрація успішна! Початковий баланс: 100 монет.",reply_markup=menu(uid))
        return
    if uid in flows:
        kind=flows[uid]
        if len(m.text)>2000:
            bot.reply_to(m,"Максимум 2000 символів."); return
        u=user(uid)
        sent=bot.send_message(ADMIN,f"{kind}\nГравець: {uid}\nНік: {u[0]}\n\n{m.text}\n\nВідповідай на це повідомлення.")
        with db() as con:
            con.execute("INSERT INTO tickets VALUES(?,?,?)",(sent.message_id,uid,kind))
        flows.pop(uid,None)
        bot.reply_to(m,"Дякуємо! Повідомлення передано адміністратору.")
        return
    u=user(uid)
    if not u:
        bot.reply_to(m,"Натисни /start"); return
    if m.text=="👤 Профіль":
        bot.reply_to(m,f"Нік: {u[0]}\nID: {uid}\nБаланс: {u[1]} монет")
    elif m.text=="💰 Баланс":
        bot.reply_to(m,f"Баланс: {u[1]} монет")
    elif m.text in ("⭐ Донат","💳 Донат"):
        k=types.InlineKeyboardMarkup()
        for stars,coins in PACKS.items():
            k.add(types.InlineKeyboardButton(f"{stars} ⭐ — {coins} монет",callback_data=f"stars:{stars}"))
        bot.send_message(uid,"Підтримай Kub Online через Telegram Stars:",reply_markup=k)
    elif m.text=="✉️ Зв’язок з адміном":
        flows[uid]="Зв’язок з адміном"
        bot.reply_to(m,"Напиши повідомлення адміністратору.")
    elif m.text=="🐞 Повідомити про баг":
        flows[uid]="Баг"
        bot.reply_to(m,"Опиши баг та як його повторити.")
    elif m.text=="📋 Заявки":
        k=types.InlineKeyboardMarkup()
        for label in ("Розробник","Медіапартнер","Тестер"):
            k.add(types.InlineKeyboardButton(label,callback_data="apply:"+label))
        bot.send_message(uid,"Обери тип заявки:",reply_markup=k)
    elif m.text=="🔗 Прив’язати акаунт":
        code=secrets.token_hex(4).upper()
        with db() as con:
            con.execute("INSERT INTO links(user_id,code) VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET code=excluded.code",(uid,code))
        bot.reply_to(m,"Код: "+code+"\nПідтвердження потребує підключення сервера гри.")
    elif m.text=="🛡️ Адмінка" and uid==ADMIN:
        with db() as con:
            count=con.execute("SELECT count(*) FROM users").fetchone()[0]
            total=con.execute("SELECT COALESCE(sum(stars),0) FROM payments").fetchone()[0]
        bot.reply_to(m,f"👑 Адмін-панель\nГравців: {count}\nДонатів: {total} ⭐\nВидача: /give ID сума")

@bot.callback_query_handler(func=lambda c: c.data.startswith("apply:"))
def apply(c):
    if not user(c.from_user.id):
        bot.answer_callback_query(c.id,"Спочатку /start",show_alert=True); return
    flows[c.from_user.id]="Заявка: "+c.data.split(":",1)[1]
    bot.answer_callback_query(c.id)
    bot.send_message(c.from_user.id,"Напиши заявку: нік, досвід та чому хочеш приєднатися.")

@bot.callback_query_handler(func=lambda c: c.data.startswith("stars:"))
def stars(c):
    uid=c.from_user.id
    try:
        stars=int(c.data.split(":")[1]); coins=PACKS[stars]
        if not user(uid): raise ValueError()
    except (ValueError,KeyError):
        bot.answer_callback_query(c.id,"Спочатку /start",show_alert=True); return
    bot.answer_callback_query(c.id)
    bot.send_invoice(uid,title=f"Донат Kub Online — {coins} монет",
        description="Підтримка гри Kub Online. Монети нараховуються на баланс бота.",
        invoice_payload=f"kub:{uid}:{stars}",provider_token="",currency="XTR",
        prices=[types.LabeledPrice(label="Донат",amount=stars)])

@bot.pre_checkout_query_handler(func=lambda q: True)
def checkout(q):
    uid=q.from_user.id
    try:
        prefix, owner, stars=q.invoice_payload.split(":")
        valid=prefix=="kub" and int(owner)==uid and int(stars) in PACKS and q.currency=="XTR" and q.total_amount==int(stars) and bool(user(uid))
    except (ValueError,KeyError):
        valid=False
    bot.answer_pre_checkout_query(q.id,ok=valid,error_message=None if valid else "Помилка рахунку. Створи новий.")

@bot.message_handler(content_types=["successful_payment"])
def paid(m):
    uid=m.from_user.id
    pay=m.successful_payment
    try:
        prefix,owner,stars=pay.invoice_payload.split(":")
        stars=int(stars)
        if prefix!="kub" or int(owner)!=uid or pay.currency!="XTR" or pay.total_amount!=stars or stars not in PACKS: return
    except (ValueError,KeyError):
        return
    coins=PACKS[stars]
    with lock:
        con=db()
        try:
            con.execute("BEGIN IMMEDIATE")
            cur=con.execute("INSERT OR IGNORE INTO payments VALUES(?,?,?,?)",(pay.telegram_payment_charge_id,uid,stars,coins))
            if cur.rowcount:
                con.execute("UPDATE users SET balance=balance+? WHERE id=?",(coins,uid))
            con.commit()
        finally:
            con.close()
    if not cur.rowcount: return
    bot.send_message(uid,f"Дякуємо за донат! Нараховано {coins} монет.")
    u=user(uid)
    username="@"+m.from_user.username if m.from_user.username else "немає"
    bot.send_message(ADMIN,f"💎 Новий донат у Kub Online!\n👤 Telegram: {username}\n🆔 ID: {uid}\n🎮 Ігровий нік: {u[0]}\n⭐ Донат: {stars} Stars\n💰 Нараховано: {coins} монет")

print("Бот запущено")
bot.infinity_polling()

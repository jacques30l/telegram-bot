from telegram import Update, ReplyKeyboardMarkup
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes
import sqlite3
import os

# --- ENV VARIABLES ---
TOKEN = "8765536555:AAGsRahC0NkuPraBd774RKXDnyKzD_a-clk"
ADMIN_ID = 7690529024

# --- DATABASE ---
conn = sqlite3.connect("bot.db", check_same_thread=False)
cursor = conn.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    referrals INTEGER DEFAULT 0,
    points INTEGER DEFAULT 0,
    referred_by INTEGER
)
""")
conn.commit()

# --- MENU ---
menu = [["/start", "/balance"], ["/referrals", "/help"]]
markup = ReplyKeyboardMarkup(menu, resize_keyboard=True)

# --- FUNCTIONS ---
def add_user(user_id, referrer_id=None):
    cursor.execute("SELECT * FROM users WHERE user_id=?", (user_id,))
    if cursor.fetchone() is None:
        cursor.execute(
            "INSERT INTO users (user_id, referrals, points, referred_by) VALUES (?, ?, ?, ?)",
            (user_id, 0, 0, referrer_id)
        )
        conn.commit()

        if referrer_id and referrer_id != user_id:
            cursor.execute(
                "UPDATE users SET referrals = referrals + 1, points = points + 10 WHERE user_id=?",
                (referrer_id,)
            )
            conn.commit()

def get_user(user_id):
    cursor.execute("SELECT referrals, points FROM users WHERE user_id=?", (user_id,))
    return cursor.fetchone()

def get_all_users():
    cursor.execute("SELECT user_id FROM users")
    return cursor.fetchall()

# --- COMMANDS ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id

    referrer_id = None
    if context.args:
        try:
            referrer_id = int(context.args[0])
        except:
            pass

    add_user(user_id, referrer_id)

    referral_link = f"https://t.me/{context.bot.username}?start={user_id}"

    await update.message.reply_text(
        f"👊 Welcome!\n\n"
        f"🎁 Earn points by inviting friends\n\n"
        f"🔗 Your link:\n{referral_link}",
        reply_markup=markup
    )

async def balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    data = get_user(user_id)

    if data:
        referrals, points = data
        await update.message.reply_text(f"💰 Points: {points}\n👥 Referrals: {referrals}")
    else:
        await update.message.reply_text("Use /start first")

async def referrals(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    data = get_user(user_id)

    if data:
        referrals, _ = data
        await update.message.reply_text(f"👥 You have {referrals} referrals")
    else:
        await update.message.reply_text("Use /start first")

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📋 Commands:\n/start\n/balance\n/referrals\n/help"
    )

# --- ADMIN ---
async def broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return

    message = " ".join(context.args)
    users = get_all_users()

    for user in users:
        try:
            await context.bot.send_message(chat_id=user[0], text=message)
        except:
            pass

    await update.message.reply_text("✅ Broadcast sent")

async def addpoints(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return

    user_id = int(context.args[0])
    points = int(context.args[1])

    cursor.execute("UPDATE users SET points = points + ? WHERE user_id=?", (points, user_id))
    conn.commit()

    await update.message.reply_text("✅ Points added")

# --- MAIN ---
def main():
    app = (
    ApplicationBuilder()
    .token(TOKEN)
    .connect_timeout(60)
    .read_timeout(60)
    .build()
)

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("balance", balance))
    app.add_handler(CommandHandler("referrals", referrals))
    app.add_handler(CommandHandler("help", help_command))

    app.add_handler(CommandHandler("broadcast", broadcast))
    app.add_handler(CommandHandler("addpoints", addpoints))

    print("🔥 Bot running on server...")
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()

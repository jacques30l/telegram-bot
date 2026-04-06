
import asyncio
import logging
import os
import aiosqlite
from dotenv import load_dotenv

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

# Load environment variables from .env file
load_dotenv()

# Configure logging
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)

# Environment variables
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID")) if os.getenv("ADMIN_ID") else None
DATABASE_PATH = "bot.db"

# Ensure TOKEN and ADMIN_ID are set
if not TOKEN:
    logger.error("TELEGRAM_BOT_TOKEN environment variable not set.")
    exit(1)
if not ADMIN_ID:
    logger.warning("ADMIN_ID environment variable not set. Admin commands will not be available.")

# Database initialization
async def init_db():
    async with aiosqlite.connect(DATABASE_PATH) as db:
        await db.execute("PRAGMA journal_mode=WAL;") # Enable WAL mode
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                telegram_id INTEGER UNIQUE NOT NULL,
                referral_count INTEGER DEFAULT 0,
                points INTEGER DEFAULT 0,
                referrer_id INTEGER
            );
        """)
        await db.commit()
    logger.info("Database initialized and WAL mode enabled.")

# Helper function to get user data
async def get_user(telegram_id: int):
    async with aiosqlite.connect(DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row # Return rows as dict-like objects
        cursor = await db.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
        user = await cursor.fetchone()
        return user

# Helper function to update user data
async def update_user(telegram_id: int, referral_count: int = None, points: int = None):
    async with aiosqlite.connect(DATABASE_PATH) as db:
        if referral_count is not None and points is not None:
            await db.execute("UPDATE users SET referral_count = ?, points = ? WHERE telegram_id = ?",
                             (referral_count, points, telegram_id))
        elif referral_count is not None:
            await db.execute("UPDATE users SET referral_count = ? WHERE telegram_id = ?",
                             (referral_count, telegram_id))
        elif points is not None:
            await db.execute("UPDATE users SET points = ? WHERE telegram_id = ?",
                             (points, telegram_id))
        await db.commit()

# Command handlers
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    username = update.effective_user.username
    first_name = update.effective_user.first_name

    user = await get_user(user_id)

    if not user:
        referrer_id = None
        if context.args:
            try:
                potential_referrer_id = int(context.args[0])
                # Validate referrer_id: must be a different user and must exist in the database
                if potential_referrer_id != user_id:
                    referrer = await get_user(potential_referrer_id)
                    if referrer:
                        referrer_id = potential_referrer_id
                        # Update referrer's count and points
                        await update_user(referrer_id, referral_count=referrer['referral_count'] + 1, points=referrer['points'] + 10)
                        await update_user(user_id, points=0) # New user starts with 0 points, not 10 as per original description
                        await context.bot.send_message(chat_id=referrer_id,
                                                       text=f"🎉 Your referral link was used by {first_name or username or 'a new user'}! You gained 1 referral and 10 points.")
                        logger.info(f"User {user_id} referred by {referrer_id}. Referrer updated.")
                    else:
                        await update.message.reply_text("Invalid referrer ID. Please check your link or try again.")
                        logger.warning(f"Invalid referrer ID {potential_referrer_id} provided by {user_id}.")
                else:
                    await update.message.reply_text("You cannot refer yourself.")
                    logger.warning(f"User {user_id} tried to refer themselves.")
            except ValueError:
                await update.message.reply_text("Invalid referral link format. Please use the correct link.")
                logger.warning(f"Invalid referral link format provided by {user_id}.")
            except Exception as e:
                logger.error(f"Error processing referral for user {user_id}: {e}")
                await update.message.reply_text("An error occurred while processing your referral. Please try again later.")

        async with aiosqlite.connect(DATABASE_PATH) as db:
            await db.execute("INSERT INTO users (telegram_id, referrer_id) VALUES (?, ?)", (user_id, referrer_id))
            await db.commit()
        logger.info(f"New user registered: {user_id} (referrer: {referrer_id})")
        await update.message.reply_text(
            f"Welcome! You have been registered. Your referral link is: https://t.me/{context.bot.username}?start={user_id}"
        )
    else:
        await update.message.reply_text(
            f"Welcome back! Your referral link is: https://t.me/{context.bot.username}?start={user_id}"
        )

async def balance(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    user = await get_user(user_id)

    if user:
        await update.message.reply_text(f"You have {user['points']} points and {user['referral_count']} referrals.")
    else:
        await update.message.reply_text("You are not registered yet. Use /start to register.")

async def referrals(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    user = await get_user(user_id)

    if user:
        await update.message.reply_text(f"You have {user['referral_count']} referrals.")
    else:
        await update.message.reply_text("You are not registered yet. Use /start to register.")

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    help_text = (
        "Here are the available commands:\n"
        "/start - Register and get your referral link\n"
        "/balance - Check your points and referral count\n"
        "/referrals - Check your referral count\n"
        "/help - Show this help message\n"
    )
    if update.effective_user.id == ADMIN_ID:
        help_text += (
            "\nAdmin Commands:\n"
            "/broadcast <message> - Send a message to all users\n"
            "/addpoints <user_id> <points> - Manually add points to a user\n"
        )
    await update.message.reply_text(help_text)

# Admin commands
async def broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("You are not authorized to use this command.")
        return

    if not context.args:
        await update.message.reply_text("Usage: /broadcast <message>")
        return

    message_to_send = " ".join(context.args)
    sent_count = 0
    failed_count = 0

    async with aiosqlite.connect(DATABASE_PATH) as db:
        cursor = await db.execute("SELECT telegram_id FROM users")
        users = await cursor.fetchall()

    for user_row in users:
        user_id = user_row[0]
        try:
            await context.bot.send_message(chat_id=user_id, text=message_to_send)
            sent_count += 1
            await asyncio.sleep(0.05)  # Small delay to avoid rate limits
        except Exception as e:
            logger.error(f"Failed to send broadcast to user {user_id}: {e}")
            failed_count += 1

    await update.message.reply_text(f"Broadcast complete. Sent to {sent_count} users, failed for {failed_count} users.")

async def addpoints(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("You are not authorized to use this command.")
        return

    if len(context.args) != 2:
        await update.message.reply_text("Usage: /addpoints <user_id> <points>")
        return

    try:
        target_user_id = int(context.args[0])
        points_to_add = int(context.args[1])
    except ValueError:
        await update.message.reply_text("Invalid arguments. <user_id> and <points> must be integers.")
        return

    user = await get_user(target_user_id)

    if not user:
        await update.message.reply_text(f"User with ID {target_user_id} not found.")
        return

    try:
        new_points = user['points'] + points_to_add
        await update_user(target_user_id, points=new_points)
        await update.message.reply_text(f"Successfully added {points_to_add} points to user {target_user_id}. New balance: {new_points}.")
        await context.bot.send_message(chat_id=target_user_id, text=f"🎉 You have received {points_to_add} points!")
        logger.info(f"Admin {update.effective_user.id} added {points_to_add} points to user {target_user_id}.")
    except Exception as e:
        logger.error(f"Error adding points to user {target_user_id}: {e}")
        await update.message.reply_text("An error occurred while adding points. Please try again later.")

async def main() -> None:
    # Initialize database
    await init_db()

    # Create the Application and pass your bot's token.
    application = Application.builder().token(TOKEN).build()

    # Register command handlers
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("balance", balance))
    application.add_handler(CommandHandler("referrals", referrals))
    application.add_handler(CommandHandler("help", help_command))

    # Register admin command handlers if ADMIN_ID is set
    if ADMIN_ID:
        application.add_handler(CommandHandler("broadcast", broadcast))
        application.add_handler(CommandHandler("addpoints", addpoints))

    # Run the bot until the user presses Ctrl-C
    logger.info("Bot started. Press Ctrl-C to stop.")
    await application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    asyncio.run(main())

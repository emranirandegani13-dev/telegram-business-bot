

import os
import sqlite3
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_IDS = {
    int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()
}
DB = "shop.db"

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(message)s",
    level=logging.INFO
)
log = logging.getLogger(__name__)


def connect():
    return sqlite3.connect(DB)


def setup():
    with connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                price INTEGER NOT NULL,
                description TEXT DEFAULT ''
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS cart (
                user_id INTEGER,
                product_id INTEGER,
                quantity INTEGER DEFAULT 1,
                PRIMARY KEY(user_id, product_id)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                username TEXT,
                address TEXT,
                items TEXT,
                total INTEGER,
                status TEXT DEFAULT 'جدید'
            )
        """)


def is_admin(user_id):
    return user_id in ADMIN_IDS


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("awaiting_address", None)
    keyboard = [
        [InlineKeyboardButton("🛍 محصولات فروشگاه", callback_data="products")],
        [InlineKeyboardButton("🛒 سبد خرید", callback_data="cart")],
        [InlineKeyboardButton("📦 سفارش‌های من", callback_data="myorders")],
    ]
    if is_admin(update.effective_user.id):
        keyboard.append([
            InlineKeyboardButton("⚙️ مدیریت فروشگاه", callback_data="admin")
        ])
    await update.message.reply_text(
        "سلام! به فروشگاه ما خوش آمدید 🌟\nاز منوی زیر استفاده کنید:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def show_products(query):
    with connect() as db:
        products = db.execute(
            "SELECT id, name, price FROM products ORDER BY id DESC"
        ).fetchall()

    if not products:
        await query.edit_message_text("هنوز محصولی ثبت نشده است.")
        return

    keyboard = [
        [InlineKeyboardButton(
            f"{name} | {price:,} تومان",
            callback_data=f"product:{pid}"
        )]
        for pid, name, price in products
    ]
    keyboard.append([InlineKeyboardButton("🏠 منوی اصلی", callback_data="home")])
    await query.edit_message_text(
        "محصول موردنظر را انتخاب کنید:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def show_product(query, pid):
    with connect() as db:
        product = db.execute(
            "SELECT name, price, description FROM products WHERE id=?",
            (pid,)
        ).fetchone()

    if not product:
        await query.edit_message_text("این محصول دیگر موجود نیست.")
        return

    name, price, description = product
    keyboard = [
        [InlineKeyboardButton("➕ افزودن به سبد خرید", callback_data=f"add:{pid}")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="products")]
    ]
    await query.edit_message_text(
        f"🛍 {name}\n\n💰 قیمت: {price:,} تومان\n\n{description}",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def show_cart(query, user_id):
    with connect() as db:
        rows = db.execute("""
            SELECT p.id, p.name, p.price, c.quantity
            FROM cart c JOIN products p ON p.id=c.product_id
            WHERE c.user_id=?
        """, (user_id,)).fetchall()

    if not rows:
        await query.edit_message_text("سبد خرید شما خالی است.")
        return

    total = sum(price * qty for _, _, price, qty in rows)
    lines = [
        f"• {name} × {qty} = {price * qty:,} تومان"
        for _, name, price, qty in rows
    ]
    keyboard = [
        [InlineKeyboardButton("🗑 حذف همه محصولات", callback_data="clearcart")],
        [InlineKeyboardButton("✅ ثبت سفارش", callback_data="checkout")],
        [InlineKeyboardButton("🏠 منوی اصلی", callback_data="home")]
    ]
    await query.edit_message_text(
        "🛒 سبد خرید شما:\n\n" + "\n".join(lines) +
        f"\n\n💰 مجموع: {total:,} تومان",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    uid = query.from_user.id
    data = query.data

    if data == "home":
        context.user_data.pop("awaiting_address", None)
        keyboard = [
            [InlineKeyboardButton("🛍 محصولات", callback_data="products")],
            [InlineKeyboardButton("🛒 سبد خرید", callback_data="cart")],
        ]
        if is_admin(uid):
            keyboard.append([
                InlineKeyboardButton("⚙️ مدیریت", callback_data="admin")
            ])
        await query.edit_message_text(
            "منوی اصلی:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif data == "products":
        await show_products(query)

    elif data.startswith("product:"):
        await show_product(query, int(data.split(":")[1]))

    elif data.startswith("add:"):
        pid = int(data.split(":")[1])
        with connect() as db:
            exists = db.execute(
                "SELECT id FROM products WHERE id=?", (pid,)
            ).fetchone()
            if not exists:
                await query.edit_message_text("محصول پیدا نشد.")
                return
            db.execute("""
                INSERT INTO cart(user_id, product_id, quantity)
                VALUES (?, ?, 1)
                ON CONFLICT(user_id, product_id)
                DO UPDATE SET quantity=quantity+1
            """, (uid, pid))
        await query.edit_message_text(
            "✅ محصول به سبد خرید اضافه شد.",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🛒 مشاهده سبد خرید", callback_data="cart")],
                [InlineKeyboardButton("🛍 ادامه خرید", callback_data="products")]
            ])
        )

    elif data == "cart":
        await show_cart(query, uid)

    elif data == "clearcart":
        with connect() as db:
            db.execute("DELETE FROM cart WHERE user_id=?", (uid,))
        await query.edit_message_text("سبد خرید خالی شد.")

    elif data == "checkout":
        with connect() as db:
            count = db.execute(
                "SELECT COUNT(*) FROM cart WHERE user_id=?", (uid,)
            ).fetchone()[0]
        if not count:
            await query.edit_message_text("سبد خرید شما خالی است.")
            return
        context.user_data["awaiting_address"] = True
        await query.edit_message_text(
            "لطفاً نام و نشانی کامل و شماره تماس خود را در یک پیام ارسال کنید."
        )

    elif data == "admin":
        if not is_admin(uid):
            await query.edit_message_text("دسترسی غیرمجاز.")
            return
        keyboard = [
            [InlineKeyboardButton("➕ افزودن محصول", callback_data="addhelp")],
            [InlineKeyboardButton("📦 مشاهده سفارش‌ها", callback_data="orders")],
            [InlineKeyboardButton("🏠 منوی اصلی", callback_data="home")]
        ]
        await query.edit_message_text(
            "پنل مدیریت فروشگاه",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif data == "addhelp":
        if not is_admin(uid):
            return
        await query.edit_message_text(
            "برای افزودن محصول این دستور را ارسال کنید:\n\n"
            "/addproduct نام محصول|قیمت به تومان|توضیحات\n\n"
            "مثال:\n/addproduct کفش|850000|کفش ورزشی"
        )

    elif data == "orders":
        if not is_admin(uid):
            return
        with connect() as db:
            rows = db.execute(
                "SELECT id, username, total, status FROM orders ORDER BY id DESC LIMIT 20"
            ).fetchall()
        if not rows:
            await query.edit_message_text("هنوز سفارشی ثبت نشده است.")
            return
        result = "\n".join(
            f"#{oid} | @{username or 'بدون نام'} | {total:,} تومان | {status}"
            for oid, username, total, status in rows
        )
        await query.edit_message_text("📦 سفارش‌های اخیر:\n\n" + result)

    elif data == "myorders":
        with connect() as db:
            rows = db.execute(
                "SELECT id, total, status FROM orders WHERE user_id=? ORDER BY id DESC",
                (uid,)
            ).fetchall()
        if not rows:
            await query.edit_message_text("هنوز سفارشی ثبت نکرده‌اید.")
            return
        result = "\n".join(
            f"سفارش #{oid} | {total:,} تومان | {status}"
            for oid, total, status in rows
        )
        await query.edit_message_text("📦 سفارش‌های شما:\n\n" + result)


async def add_product(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("دسترسی غیرمجاز.")
        return
    raw = update.message.text.partition(" ")[2]
    parts = raw.split("|", 2)
    if len(parts) != 3:
        await update.message.reply_text(
            "فرمت صحیح:\n/addproduct نام|قیمت|توضیحات"
        )
        return
    name, price_text, description = [x.strip() for x in parts]
    try:
        price = int(price_text)
        if not name or price <= 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("نام یا قیمت معتبر نیست.")
        return

    with connect() as db:
        db.execute(
            "INSERT INTO products(name, price, description) VALUES (?, ?, ?)",
            (name, price, description)
        )
    await update.message.reply_text("✅ محصول با موفقیت ثبت شد.")


async def receive_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get("awaiting_address"):
        return

    address = update.message.text.strip()
    if len(address) < 10:
        await update.message.reply_text("لطفاً نشانی و شماره تماس کامل‌تری بفرستید.")
        return

    uid = update.effective_user.id
    username = update.effective_user.username or ""
    with connect() as db:
        rows = db.execute("""
            SELECT p.name, p.price, c.quantity
            FROM cart c JOIN products p ON p.id=c.product_id
            WHERE c.user_id=?
        """, (uid,)).fetchall()

        if not rows:
            context.user_data.pop("awaiting_address", None)
            await update.message.reply_text("سبد خرید شما خالی است.")
            return

        total = sum(price * qty for _, price, qty in rows)
        items = "\n".join(
            f"{name} × {qty} ({price * qty:,} تومان)"
            for name, price, qty in rows
        )
        cursor = db.execute("""
            INSERT INTO orders(user_id, username, address, items, total)
            VALUES (?, ?, ?, ?, ?)
        """, (uid, username, address, items, total))
        order_id = cursor.lastrowid
        db.execute("DELETE FROM cart WHERE user_id=?", (uid,))

    context.user_data.pop("awaiting_address", None)
    await update.message.reply_text(
        f"✅ سفارش شما ثبت شد!\nشماره سفارش: #{order_id}\n"
        f"مبلغ: {total:,} تومان\n\nمدیر فروشگاه برای هماهنگی پرداخت و ارسال با شما تماس می‌گیرد."
    )

    for admin_id in ADMIN_IDS:
        try:
            await context.bot.send_message(
                admin_id,
                f"📦 سفارش جدید #{order_id}\n"
                f"کاربر: @{username or 'بدون نام'}\n"
                f"شناسه: {uid}\n\n{items}\n\n"
                f"مبلغ: {total:,} تومان\nنشانی و تماس:\n{address}"
            )
        except Exception:
            log.exception("Could not notify admin %s", admin_id)


async def error_handler(update, context):
    log.exception("Bot error", exc_info=context.error)


def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN environment variable is missing.")
    if not ADMIN_IDS:
        raise RuntimeError("ADMIN_IDS environment variable is missing.")

    setup()
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("addproduct", add_product))
    app.add_handler(CallbackQueryHandler(callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, receive_message))
    app.add_error_handler(error_handler)

    log.info("Shop bot is starting...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()

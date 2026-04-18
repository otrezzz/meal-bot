import os
import random
import pandas as pd

from telegram import Update, ReplyKeyboardMarkup
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes

# 🔐 токен из Render
TOKEN = os.getenv("BOT_TOKEN")

# 📊 читаем базу блюд
df = pd.read_csv("meals.csv")

# ===================== ЛОГИКА =====================

def pick(lst, used):
    available = [x for x in lst if x not in used]
    return random.choice(available) if available else random.choice(lst)

def generate_menu(days=7):
    menu = []
    used = []

    for i in range(days):
        breakfast = pick(df[df["Тип"]=="завтрак"]["Название"].tolist(), used)
        soup = pick(df[df["Категория"]=="первое"]["Название"].tolist(), used)
        salad = random.choice(df[df["Категория"]=="салат"]["Название"].tolist())
        dinner = pick(df[df["Категория"].isin(["основное","паста","полуфабрикат"])]["Название"].tolist(), used)

        used = [breakfast, soup, dinner]

        menu.append({
            "day": i+1,
            "breakfast": breakfast,
            "lunch": f"{soup} + {salad}",
            "dinner": dinner
        })

    return menu

def generate_shopping(menu):
    shopping = {}
    all_products = set()

    for day in menu:
        products = set()

        for meal in [day["breakfast"], day["lunch"], day["dinner"]]:
            row = df[df["Название"] == meal.split(" + ")[0]]
            if not row.empty:
                items = row.iloc[0]["Продукты"].split(",")
                for i in items:
                    products.add(i.strip())

        shopping[f"День {day['day']}"] = sorted(products)
        all_products.update(products)

    return shopping, sorted(all_products)

# ===================== ТЕКСТ =====================

def menu_text(menu):
    text = "🍽 Меню на неделю:\n\n"
    for d in menu:
        text += f"День {d['day']}\n"
        text += f"🍳 {d['breakfast']}\n"
        text += f"🍲 {d['lunch']}\n"
        text += f"🍗 {d['dinner']}\n\n"
    return text

def shopping_text(shopping, all_products):
    text = "🛒 Список покупок:\n\n"
    for day, items in shopping.items():
        text += f"{day}\n"
        for i in items:
            text += f"- {i}\n"
        text += "\n"

    text += "🧾 Общий список:\n"
    for i in all_products:
        text += f"- {i}\n"

    return text

# ===================== БОТ =====================

keyboard = [
    ["🔥 Составить меню"],
    ["🛒 Список покупок"]
]

reply_markup = ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

# память (временно)
user_data = {}

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Привет! Я помогу составить меню 🍽",
        reply_markup=reply_markup
    )

async def handle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text

    if text == "🔥 Составить меню":
        menu = generate_menu()
        shopping, all_products = generate_shopping(menu)

        user_data["menu"] = menu
        user_data["shopping"] = (shopping, all_products)

        await update.message.reply_text(menu_text(menu))

    elif text == "🛒 Список покупок":
        if "shopping" in user_data:
            shopping, all_products = user_data["shopping"]
            await update.message.reply_text(shopping_text(shopping, all_products))
        else:
            await update.message.reply_text("Сначала сгенерируй меню")

# ===================== ЗАПУСК =====================

def main():
    app = ApplicationBuilder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT, handle))

    print("Бот запущен...")
    app.run_polling()

if __name__ == "__main__":
    main()
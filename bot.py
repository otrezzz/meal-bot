import random
import pandas as pd
from telegram import Update, ReplyKeyboardMarkup
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes, MessageHandler, filters

# ===== ДАННЫЕ =====
df = pd.read_csv("meals.csv")

user_settings = {}
user_menus = {}

# ===== СТИЛИ КУХНИ =====
def get_style(name: str):
    n = str(name).lower()
    if any(x in n for x in ["рамен", "том", "удон", "фунчоза"]):
        return "азиатская"
    if any(x in n for x in ["паста", "карбонара", "болоньезе"]):
        return "итальянская"
    if any(x in n for x in ["борщ", "солянка", "окрошка"]):
        return "русская"
    return "универсальная"

def styles_compatible(a: str, b: str):
    # допускаем совпадение стиля или универсальность
    return a == b or a == "универсальная" or b == "универсальная"

# ===== КНОПКИ =====
def main_kb():
    return ReplyKeyboardMarkup([
        ["🔥 Составить меню"],
        ["⚙️ Настройки"]
    ], resize_keyboard=True)

def days_kb(menu):
    buttons, row = [], []
    for i in range(len(menu)):
        row.append(f"День {i+1}")
        if len(row) == 3:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append(["⬅️ Назад"])
    return ReplyKeyboardMarkup(buttons, resize_keyboard=True)

def day_actions_kb():
    return ReplyKeyboardMarkup([
        ["🔁 Завтрак", "🍲 Обед"],
        ["🍖 Ужин", "🥗 Легче"],
        ["⬅️ Назад к дням"]
    ], resize_keyboard=True)

def settings_kb():
    return ReplyKeyboardMarkup([
        ["🚫 Без мяса", "🚫 Без рыбы"],
        ["⬅️ Назад"]
    ], resize_keyboard=True)

# ===== ФИЛЬТРЫ =====
def filter_meals(df, user_id):
    settings = user_settings.get(user_id, {})
    data = df.copy()

    if settings.get("no_meat"):
        data = data[~data["Ингредиенты"].str.contains("курица|мясо|говядина|свинина", case=False, na=False)]

    if settings.get("no_fish"):
        data = data[~data["Ингредиенты"].str.contains("рыба|тунец|лосось", case=False, na=False)]

    return data

# ===== БЕЗОПАСНЫЙ ВЫБОР =====
def safe_pick(df_cat, last_ing, prefer=None):
    if df_cat.empty:
        return None

    options = df_cat.copy()

    # анти-повторы ингредиентов (последние 2 дня)
    def bad(row):
        ing = [x.strip() for x in str(row["Ингредиенты"]).split(";") if x]
        return len(set(ing) & last_ing) > 1

    try:
        options = options[~options.apply(bad, axis=1)]
    except:
        pass

    if options.empty:
        options = df_cat

    # баланс тяжести
    if prefer == "light":
        tmp = options[options["Тяжесть"].isin(["лёгкое","среднее"])]
        if not tmp.empty:
            options = tmp
    elif prefer == "heavy":
        tmp = options[options["Тяжесть"].isin(["среднее","тяжёлое"])]
        if not tmp.empty:
            options = tmp

    # финальный выбор
    try:
        return options.sample(1).iloc[0]
    except:
        return df_cat.sample(1).iloc[0]

# ===== ГЕНЕРАЦИЯ МЕНЮ =====
def generate_menu(user_id, days=7):
    data = filter_meals(df, user_id)

    menu = []
    recent_ingredients = []

    for day_index in range(days):
        # тип дня: light / normal / heavy
        day_type = ["light", "normal", "heavy"][day_index % 3]

        # ингредиенты последних 2 дней
        last_ing = set()
        for ing_list in recent_ingredients[-2:]:
            last_ing.update([x.strip() for x in ing_list if x])

        breakfasts = data[data["Тип"]=="завтрак"]
        soups = data[data["Категория"]=="первое"]
        salads = data[data["Категория"]=="салат"]
        dinners = data[data["Категория"].isin(["основное","паста","полуфабрикат"])]

        # завтрак — лёгкий
        b = safe_pick(breakfasts, last_ing, prefer="light")

        # обед: суп + салат с учётом стиля
        soup = safe_pick(soups, last_ing, prefer="light" if day_type=="light" else "heavy")
        if soup is None:
            continue

        soup_style = get_style(soup["Название"])
        salads_ok = salads[salads["Название"].apply(lambda x: styles_compatible(get_style(x), soup_style))]
        if salads_ok.empty:
            salads_ok = salads

        sal = safe_pick(salads_ok, last_ing)

        # ужин — баланс относительно типа дня
        if day_type == "heavy":
            d = safe_pick(dinners, last_ing, prefer="light")   # разгружаем
        elif day_type == "light":
            d = safe_pick(dinners, last_ing, prefer="heavy")   # можно плотнее
        else:
            d = safe_pick(dinners, last_ing)

        if any(x is None for x in [b, soup, sal, d]):
            continue

        # собираем ингредиенты дня
        ing_day = []
        for row in [b, soup, sal, d]:
            ing_day.extend([x.strip() for x in str(row["Ингредиенты"]).split(";") if x])

        recent_ingredients.append(ing_day)

        menu.append({
            "Завтрак": b["Название"],
            "Обед": f"{soup['Название']} + {sal['Название']}",
            "Ужин": d["Название"]
        })

    return menu

# ===== СПИСОК ПОКУПОК =====
def generate_shopping_list(menu):
    text = "🛒 Список покупок:\n\n"
    all_ing = []

    for i, day in enumerate(menu):
        ing = []

        for meal in [day["Завтрак"], day["Ужин"]]:
            row = df[df["Название"] == meal]
            if not row.empty:
                ing.extend(str(row.iloc[0]["Ингредиенты"]).split(";"))

        for item in day["Обед"].split(" + "):
            row = df[df["Название"] == item]
            if not row.empty:
                ing.extend(str(row.iloc[0]["Ингредиенты"]).split(";"))

        unique = sorted(set([x.strip() for x in ing if x]))
        all_ing.extend(unique)

        text += f"День {i+1}\n"
        for x in unique:
            text += f"- {x}\n"
        text += "\n"

    text += "🧾 Общий список:\n"
    for x in sorted(set(all_ing)):
        text += f"- {x}\n"

    return text

# ===== СТАРТ =====
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🍽️ План питания на неделю\n\n"
        "• составлю меню\n"
        "• учту сочетания блюд\n"
        "• соберу список покупок\n\n"
        "👇 Нажми кнопку",
        reply_markup=main_kb()
    )

# ===== ОБРАБОТКА =====
async def handle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    user_id = update.effective_user.id

    if user_id not in user_settings:
        user_settings[user_id] = {}

    # --- Создать меню ---
    if text == "🔥 Составить меню":
        m = generate_menu(user_id)
        user_menus[user_id] = m

        await update.message.reply_text(
            "✅ Меню готово! Выбери день 👇",
            reply_markup=days_kb(m)
        )

    # --- Открыть день ---
    elif text.startswith("День") and user_id in user_menus and "mode" not in user_settings[user_id]:
        menu = user_menus[user_id]
        try:
            idx = int(text.split()[1]) - 1
        except:
            return

        if 0 <= idx < len(menu):
            user_settings[user_id]["current_day"] = idx
            d = menu[idx]

            await update.message.reply_text(
                f"📅 День {idx+1}\n\n"
                f"🍳 {d['Завтрак']}\n"
                f"🍲 {d['Обед']}\n"
                f"🍖 {d['Ужин']}",
                reply_markup=day_actions_kb()
            )

    # --- Действия внутри дня ---
    elif text in ["🔁 Завтрак", "🍲 Обед", "🍖 Ужин", "🥗 Легче"]:
        if user_id not in user_menus:
            return

        idx = user_settings[user_id].get("current_day")
        if idx is None:
            return

        menu = user_menus[user_id]
        data = filter_meals(df, user_id)

        breakfasts = data[data["Тип"]=="завтрак"]
        soups = data[data["Категория"]=="первое"]
        salads = data[data["Категория"]=="салат"]
        dinners = data[data["Категория"].isin(["основное","паста","полуфабрикат"])]

        if text == "🔁 Завтрак" and not breakfasts.empty:
            menu[idx]["Завтрак"] = breakfasts.sample(1).iloc[0]["Название"]

        elif text == "🍲 Обед" and not soups.empty and not salads.empty:
            s = soups.sample(1).iloc[0]["Название"]
            s_style = get_style(s)
            salads_ok = salads[salads["Название"].apply(lambda x: styles_compatible(get_style(x), s_style))]
            if salads_ok.empty:
                salads_ok = salads
            sal = salads_ok.sample(1).iloc[0]["Название"]
            menu[idx]["Обед"] = f"{s} + {sal}"

        elif text == "🍖 Ужин" and not dinners.empty:
            menu[idx]["Ужин"] = dinners.sample(1).iloc[0]["Название"]

        elif text == "🥗 Легче":
            light = data[data["Тяжесть"].isin(["лёгкое","среднее"])]
            if not light.empty:
                menu[idx]["Ужин"] = light.sample(1).iloc[0]["Название"]

        user_menus[user_id] = menu
        d = menu[idx]

        await update.message.reply_text(
            f"✅ Обновлено\n\n"
            f"📅 День {idx+1}\n\n"
            f"🍳 {d['Завтрак']}\n"
            f"🍲 {d['Обед']}\n"
            f"🍖 {d['Ужин']}",
            reply_markup=day_actions_kb()
        )

    # --- Навигация ---
    elif text == "⬅️ Назад к дням":
        menu = user_menus.get(user_id)
        if menu:
            await update.message.reply_text("Выбери день 👇", reply_markup=days_kb(menu))

    elif text == "⚙️ Настройки":
        await update.message.reply_text("Настройки:", reply_markup=settings_kb())

    elif text == "🚫 Без мяса":
        val = not user_settings[user_id].get("no_meat", False)
        user_settings[user_id]["no_meat"] = val
        await update.message.reply_text(f"Без мяса: {val}")

    elif text == "🚫 Без рыбы":
        val = not user_settings[user_id].get("no_fish", False)
        user_settings[user_id]["no_fish"] = val
        await update.message.reply_text(f"Без рыбы: {val}")

    elif text == "⬅️ Назад":
        await update.message.reply_text("Главное меню", reply_markup=main_kb())

# ===== ЗАПУСК =====
app = ApplicationBuilder().token("8254329980:AAF4HuYJ-ln6ml3i7WUhh2Pab6Vy2Pgyzdw").build()

app.add_handler(CommandHandler("start", start))
app.add_handler(MessageHandler(filters.TEXT, handle))

print("Бот запущен...")
app.run_polling()
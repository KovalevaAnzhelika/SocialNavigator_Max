import asyncio
import os
from typing import Dict, List, Set

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram import Router
from dotenv import load_dotenv

# Load env
load_dotenv()
# Поддержка двух вариантов переменной окружения: BOT_TOKEN (Telegram) и MAX_BOT_TOKEN (запасной)
TOKEN = os.getenv("BOT_TOKEN") or os.getenv("MAX_BOT_TOKEN", "")

router = Router()
dp = Dispatcher()
dp.include_router(router)

LAST_DATA: Dict[int, Dict[str, str]] = {}

# ---- FSM ----
class Survey(StatesGroup):
    consent = State()
    region = State()
    age = State()
    disability = State()
    children = State()
    income = State()
    situation = State()
    contact = State()

# ---- Keyboards ----

def kb_yes_no() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="Да"), KeyboardButton(text="Нет")]], resize_keyboard=True)


def kb_children() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="Нет детей"), KeyboardButton(text="Ребёнок"), KeyboardButton(text="Ребёнок с ОВЗ/инвалид"), KeyboardButton(text="Сирота / без попечения")]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def kb_income() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="Малоимущие"), KeyboardButton(text="Не малоимущие"), KeyboardButton(text="Не знаю")]],
        resize_keyboard=True,
    )


def kb_situation() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Инвалидность"), KeyboardButton(text="Пожилой, нужна помощь")],
            [KeyboardButton(text="Нет жилья"), KeyboardButton(text="Безработица")],
            [KeyboardButton(text="Насилие/угроза"), KeyboardButton(text="ЧС/кризис")],
            [KeyboardButton(text="Беременность"), KeyboardButton(text="Одинокий родитель")],
            [KeyboardButton(text="Многодетная семья"), KeyboardButton(text="Долги/кредиты")],
            [KeyboardButton(text="Зависимость"), KeyboardButton(text="Вынужденный переезд")],
            [KeyboardButton(text="Другая ситуация")],
        ],
        resize_keyboard=True,
    )


def kb_age() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="До 18"), KeyboardButton(text="18-35"), KeyboardButton(text="35+")], [KeyboardButton(text="Пропустить")]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )

# ---- Helpers ----

def map_categories(answers: Dict[str, str]) -> Set[str]:
    cats: Set[str] = set()
    # ТЖС по признакам
    if answers.get("situation") in {"Нет жилья", "Безработица", "Насилие/угроза", "ЧС/кризис", "Пожилой, нужна помощь", "Беременность", "Одинокий родитель", "Многодетная семья", "Долги/кредиты", "Зависимость", "Вынужденный переезд"}:
        cats.add("ТЖС")
    if answers.get("disability") == "Да":
        cats.add("Инвалид")
    age = answers.get("age", "")
    if age == "До 18":
        cats.add("Несовершеннолетний")
    if age == "18-35":
        cats.add("Молодёжь")
    ch = answers.get("children", "")
    if ch == "Ребёнок с ОВЗ/инвалид":
        cats.add("Ребёнок-инвалид/ОВЗ")
    if ch == "Сирота / без попечения":
        cats.add("Ребёнок-сирота")
    inc = answers.get("income")
    if inc == "Малоимущие" or inc == "Не знаю":
        # При неопределённости — предложить проверку малоимущности
        cats.add("Малоимущие (проверка)")
    # Молодёжь (эвристика — попросим возраст в будущем; пока не определяем)
    return cats


def compose_rights(cats: Set[str]) -> List[str]:
    blocks: List[str] = []
    # Деньги — 178-ФЗ
    if "Малоимущие (проверка)" in cats or "ТЖС" in cats:
        blocks.append(
            "Деньги (178-ФЗ): адресная социальная помощь, соцвыплаты, соцконтракт (поддержка при трудоустройстве/переобучении/открытии ИП)."
        )
    # Услуги — 442-ФЗ
    blocks.append(
        "Услуги и сопровождение (442-ФЗ): социально-бытовые (помощь по дому, доставка продуктов/лекарств), социально-медицинские (патронаж, контроль здоровья, помощь с ТСР), социально-психологические (телефон доверия, консультации), социально-педагогические и трудовые (воспитание/обучение, сопровождение при трудоустройстве, профориентация), социально-правовые (составление обращений, жалоб, заявлений)."
    )
    # Образование/труд/медицина
    if "Инвалид" in cats or "Ребёнок-инвалид/ОВЗ" in cats:
        blocks.append(
            "Образование/труд/медицина: 181-ФЗ — равные возможности, реабилитация и ТСР, доступная среда, содействие трудоустройству. 273-ФЗ — адаптированные программы, спецучебники, ассистент, психолого-медико-социальная поддержка."
        )
    else:
        edu = "Образование/труд/медицина: помощь в профориентации и трудоустройстве, доступ к медицинским и социальным услугам по 442-ФЗ."
        if "Несовершеннолетний" in cats:
            edu += " Дополнительно: защита прав ребёнка (КДН/ПДН), поддержка семьи и обучение по адаптированным программам при необходимости."
        if "Молодёжь" in cats:
            edu += " Дополнительно: молодёжные центры, наставничество, программы старта карьеры и обучения."
        blocks.append(edu)
    return blocks


def compose_services_and_orgs(region: str, cats: Set[str]) -> List[str]:
    orgs = [
        f"Органы в вашем регионе ({region or 'укажите регион'}): УСЗН/соцзащита, МФЦ, центры занятости, образовательные организации (школа/колледж/вуз), медучреждения (поликлиника/ЦПМСП), НКО и волонтерские центры.",
        "Как подать заявление: через МФЦ или онлайн (Госуслуги). Проверьте региональные порталы соцзащиты.",
        "Документы: паспорт, СНИЛС, подтверждение состава семьи/доходов, справки об инвалидности/ИПРА (если есть), заявление по форме.",
    ]
    # Дополнение по видам услуг
    orgs.append(
        "По 442-ФЗ вам могут назначить: социально-бытовые (на дому), социально-медицинские (патронаж), психологические (консультации), педагогические/трудовые (сопровождение), правовые (помощь в обращениях)."
    )
    if "Малоимущие (проверка)" in cats:
        orgs.append(
            "Проверка малоимущности: сравните среднедушевой доход с региональным прожиточным минимумом; при подтверждении — подайте на соцпомощь/соцконтракт (178-ФЗ)."
        )
    return orgs


def compose_safety() -> str:
    return (
        "Безопасность: при насилии/угрозе — звоните 112; используйте горячие линии и кризисные центры. Навигатор поможет оформить анонимное или именное обращение в соцзащиту/КДН/полицию."
    )

# ---- Handlers ----

@router.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext):
    consent_text = (
        "Социальный навигатор\n\n"
        "Перед началом — согласие на обработку минимальных персональных данных (152-ФЗ)."
        " Мы собираем только то, что нужно для подбора мер поддержки, храним не дольше необходимого."
        " Продолжить?"
    )
    await state.set_state(Survey.consent)
    await message.answer(consent_text, reply_markup=kb_yes_no())


@router.message(Survey.consent, F.text.in_({"Да", "Нет"}))
async def consent(message: Message, state: FSMContext):
    if message.text == "Нет":
        await message.answer("Понимаю. Вы можете вернуться в любой момент командой /start.")
        await state.clear()
        return
    await state.set_state(Survey.region)
    await message.answer("Укажите ваш регион (например: Кировская область).", reply_markup=ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="Пропустить")]], resize_keyboard=True))


@router.message(Survey.region)
async def ask_region(message: Message, state: FSMContext):
    region = message.text if message.text and message.text != "Пропустить" else ""
    await state.update_data(region=region)
    await state.set_state(Survey.age)
    await message.answer("Укажите возрастную группу:", reply_markup=kb_age())


@router.message(Survey.age)
async def ask_disability(message: Message, state: FSMContext):
    choice = message.text
    if choice not in {"До 18", "18-35", "35+", "Пропустить"}:
        await message.answer("Выберите один из вариантов.", reply_markup=kb_age())
        return
    if choice != "Пропустить":
        await state.update_data(age=choice)
    await state.set_state(Survey.disability)
    await message.answer("Есть ли официально установленная инвалидность?", reply_markup=kb_yes_no())


@router.message(Survey.disability, F.text.in_({"Да", "Нет"}))
async def ask_children(message: Message, state: FSMContext):
    await state.update_data(disability=message.text)
    await state.set_state(Survey.children)
    await message.answer("Статус по детям:", reply_markup=kb_children())


@router.message(Survey.children)
async def ask_income(message: Message, state: FSMContext):
    choice = message.text
    if choice not in {"Нет детей", "Ребёнок", "Ребёнок с ОВЗ/инвалид", "Сирота / без попечения"}:
        await message.answer("Пожалуйста, выберите один из вариантов.", reply_markup=kb_children())
        return
    await state.update_data(children=choice)
    await state.set_state(Survey.income)
    await message.answer("Семья относится к малоимущим?", reply_markup=kb_income())


@router.message(Survey.income)
async def ask_situation(message: Message, state: FSMContext):
    choice = message.text
    if choice not in {"Малоимущие", "Не малоимущие", "Не знаю"}:
        await message.answer("Выберите один из вариантов.", reply_markup=kb_income())
        return
    await state.update_data(income=choice)
    await state.set_state(Survey.situation)
    await message.answer("Выберите вашу жизненную ситуацию:", reply_markup=kb_situation())


@router.message(Survey.situation)
async def ask_contact(message: Message, state: FSMContext):
    choice = message.text
    if choice not in {"Инвалидность", "Пожилой, нужна помощь", "Нет жилья", "Безработица", "Насилие/угроза", "ЧС/кризис", "Беременность", "Одинокий родитель", "Многодетная семья", "Долги/кредиты", "Зависимость", "Вынужденный переезд", "Другая ситуация"}:
        await message.answer("Пожалуйста, выберите один из вариантов.", reply_markup=kb_situation())
        return
    await state.update_data(situation=choice)
    await state.set_state(Survey.contact)
    await message.answer("Укажите способ связи (телефон или email).")


def _valid_contact(text: str) -> bool:
    digits = ''.join(ch for ch in text if ch.isdigit())
    return ("@" in text and "." in text) or len(digits) >= 6


@router.message(Survey.contact)
async def finish(message: Message, state: FSMContext):
    contact = message.text.strip()
    if not _valid_contact(contact):
        await message.answer("Введите телефон или email.")
        return
    await state.update_data(contact=contact)
    data = await state.get_data()
    cats = map_categories(data)
    rights_blocks = compose_rights(cats)
    services_orgs = compose_services_and_orgs(data.get("region", ""), cats)
    safety = compose_safety()
    appeal_lines: List[str] = []
    region = data.get("region", "") or "укажите регион"
    who = f"УСЗН/МФЦ региона {region}"
    cats_text = ", ".join(cats) if cats else "уточнить категории"
    situation = data.get("situation", "") or "уточнить ситуацию"
    appeal_lines.append("Кому: " + who)
    appeal_lines.append("Прошу назначить меры социальной поддержки и услуги.")
    appeal_lines.append("Категории: " + cats_text)
    appeal_lines.append("Ситуация: " + situation)
    appeal_lines.append("Контакт: " + data.get("contact", "укажите контакт"))
    appeal_lines.append("Приложения: паспорт, СНИЛС, подтверждение доходов/состава семьи, справки, заявление.")
    lines: List[str] = []
    lines.append("Ваш статус (на основе ответов): " + ", ".join(cats) if cats else "Нуждается в уточнении")
    lines.append("")
    lines.append("Что вы можете получить в деньгах:")
    lines.append("- " + rights_blocks[0])
    lines.append("")
    lines.append("Какие услуги и сопровождение вам положены:")
    lines.append("- " + rights_blocks[1])
    lines.append("")
    lines.append("На что можете рассчитывать в образовании/труде/медицине:")
    lines.append("- " + rights_blocks[2])
    lines.append("")
    lines.append("Подбор конкретных услуг и организаций:")
    for s in services_orgs:
        lines.append("- " + s)
    lines.append("")
    lines.append("Безопасность и кризисные ситуации:")
    lines.append("- " + safety)
    lines.append("")
    lines.append("Шаблон обращения:")
    for s in appeal_lines:
        lines.append("- " + s)
    lines.append("")
    lines.append("Как действовать дальше: соберите документы, запишитесь в МФЦ/УСЗН или подайте онлайн на Госуслугах. Навигатор может помочь сформировать текст обращения.")
    await message.answer("\n".join(lines))
    LAST_DATA[message.from_user.id] = data
    await state.clear()


@router.message(Command("help"))
async def cmd_help(message: Message):
    await message.answer(
        "Команды:\n"
        "/start — запустить навигатор и пройти 3–5 вопросов\n"
        "/help — описание возможностей\n\n"
        "Навигатор опирается на Конституцию РФ, 442-ФЗ, 178-ФЗ, 181-ФЗ, 273-ФЗ, 489-ФЗ и соблюдает 152-ФЗ (персональные данные)."
    )


@router.message(Command("appeal"))
async def cmd_appeal(message: Message):
    data = LAST_DATA.get(message.from_user.id)
    if not data:
        await message.answer("Сначала пройдите опрос командой /start.")
        return
    cats = map_categories(data)
    region = data.get("region", "") or "укажите регион"
    who = f"УСЗН/МФЦ региона {region}"
    cats_text = ", ".join(cats) if cats else "уточнить категории"
    situation = data.get("situation", "") or "уточнить ситуацию"
    lines = [
        "Шаблон обращения:",
        "Кому: " + who,
        "Прошу назначить меры социальной поддержки и услуги.",
        "Категории: " + cats_text,
        "Ситуация: " + situation,
        "Приложения: паспорт, СНИЛС, подтверждение доходов/состава семьи, справки, заявление.",
        "Связь: укажите телефон/email",
    ]
    await message.answer("\n".join(lines))


async def main():
    if not TOKEN:
        print("[Ошибка] BOT_TOKEN не задан в .env")
        return
    try:
        bot = Bot(TOKEN)
    except Exception:
        print("[Ошибка] Неверный формат токена Telegram. Укажите корректный BOT_TOKEN вида <digits>:<secret> или используйте MAX_BOT_TOKEN для MAX.")
        return
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
import os
import time
from typing import Dict, List, Optional, Set

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel
from dotenv import load_dotenv

load_dotenv()

MAX_BOT_TOKEN = os.getenv("MAX_BOT_TOKEN", "")
RATE_LIMIT_PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", "30"))
REDIS_URL = os.getenv("REDIS_URL", "")

app = FastAPI(title="Социальный навигатор (Max чат-бот)")

# ---- Conversation state management ----
class State:
    CONSENT = "consent"
    REGION = "region"
    AGE = "age"
    DISABILITY = "disability"
    CHILDREN = "children"
    INCOME = "income"
    SITUATION = "situation"
    CONTACT = "contact"
    DONE = "done"


class Session(BaseModel):
    state: str = State.CONSENT
    answers: Dict[str, str] = {}


SESSIONS: Dict[str, Session] = {}
RATE_BUCKETS: Dict[str, List[float]] = {}

redis_client = None
if REDIS_URL:
    try:
        from redis import asyncio as redis
        redis_client = redis.from_url(REDIS_URL)
    except Exception:
        redis_client = None

async def get_session(user_id: str) -> Optional[Session]:
    if redis_client:
        data = await redis_client.get(f"sess:{user_id}")
        if data:
            return Session.model_validate_json(data.decode())
        return None
    return SESSIONS.get(user_id)

async def save_session(user_id: str, session: Session) -> None:
    if redis_client:
        await redis_client.set(f"sess:{user_id}", session.model_dump_json())
        return
    SESSIONS[user_id] = session

async def delete_session(user_id: str) -> None:
    if redis_client:
        await redis_client.delete(f"sess:{user_id}")
        return
    SESSIONS.pop(user_id, None)

def check_rate(user_id: str) -> None:
    now = time.time()
    bucket = RATE_BUCKETS.get(user_id, [])
    bucket = [t for t in bucket if now - t < 60]
    if len(bucket) >= RATE_LIMIT_PER_MINUTE:
        raise HTTPException(status_code=429, detail="Too Many Requests")
    bucket.append(now)
    RATE_BUCKETS[user_id] = bucket


# ---- Request/Response models ----
class MaxMessage(BaseModel):
    user_id: str
    text: str


class MaxReply(BaseModel):
    reply: str
    options: List[str] = []
    done: bool = False


# ---- Helper logic (mapping and composition) ----

def map_categories(answers: Dict[str, str]) -> Set[str]:
    cats: Set[str] = set()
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
    if inc in {"Малоимущие", "Не знаю"}:
        cats.add("Малоимущие (проверка)")
    return cats


def compose_rights(cats: Set[str]) -> List[str]:
    blocks: List[str] = []
    blocks.append(
        "Деньги (178-ФЗ): адресная социальная помощь, соцвыплаты, соцконтракт (поддержка при трудоустройстве/переобучении/открытии ИП)."
    )
    blocks.append(
        "Услуги и сопровождение (442-ФЗ): социально-бытовые (помощь по дому, доставка продуктов/лекарств), социально-медицинские (патронаж, контроль здоровья, помощь с ТСР), социально-психологические (телефон доверия, консультации), социально-педагогические и трудовые (воспитание/обучение, сопровождение при трудоустройстве, профориентация), социально-правовые (составление обращений, жалоб, заявлений)."
    )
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


def compose_appeal(answers: Dict[str, str], cats: Set[str]) -> str:
    region = answers.get("region", "") or "укажите регион"
    who = f"УСЗН/МФЦ региона {region}"
    cats_text = ", ".join(cats) if cats else "уточнить категории"
    situation = answers.get("situation", "") or "уточнить ситуацию"
    body = [
        f"Кому: {who}",
        f"Прошу назначить меры социальной поддержки и услуги.",
        f"Категории: {cats_text}",
        f"Ситуация: {situation}",
        f"Контакт: {answers.get('contact', 'укажите контакт')}",
        "Приложения: паспорт, СНИЛС, подтверждение доходов/состава семьи, справки, заявление.",
        "Связь: укажите телефон/email",
    ]
    return "\n".join(body)


# ---- Prompting logic ----

def prompt_for_state(state: str, answers: Dict[str, str]) -> MaxReply:
    if state == State.CONSENT:
        return MaxReply(
            reply=(
                "Социальный навигатор\n\nПеред началом — согласие на обработку минимальных персональных данных (152-ФЗ). "
                "Собираем только необходимое для подбора мер поддержки, храним не дольше необходимого. Продолжить?"
            ),
            options=["Да", "Нет"],
        )
    if state == State.REGION:
        return MaxReply(reply="Укажите ваш регион (например: Кировская область).", options=["Пропустить"])
    if state == State.AGE:
        return MaxReply(reply="Укажите возрастную группу:", options=["До 18", "18-35", "35+", "Пропустить"])
    if state == State.DISABILITY:
        return MaxReply(reply="Есть ли официально установленная инвалидность?", options=["Да", "Нет"])
    if state == State.CHILDREN:
        return MaxReply(
            reply="Статус по детям:",
            options=["Нет детей", "Ребёнок", "Ребёнок с ОВЗ/инвалид", "Сирота / без попечения"],
        )
    if state == State.INCOME:
        return MaxReply(reply="Семья относится к малоимущим?", options=["Малоимущие", "Не малоимущие", "Не знаю"])
    if state == State.SITUATION:
        return MaxReply(
            reply="Выберите вашу жизненную ситуацию:",
            options=[
                "Инвалидность",
                "Пожилой, нужна помощь",
                "Нет жилья",
                "Безработица",
                "Насилие/угроза",
                "ЧС/кризис",
                "Беременность",
                "Одинокий родитель",
                "Многодетная семья",
                "Долги/кредиты",
                "Зависимость",
                "Вынужденный переезд",
                "Другая ситуация",
            ],
        )
    if state == State.CONTACT:
        return MaxReply(reply="Укажите способ связи (телефон или email).")
    return MaxReply(reply="Готово.", done=True)


def validate_choice(state: str, text: str) -> bool:
    valid: Dict[str, Set[str]] = {
        State.CONSENT: {"Да", "Нет"},
        State.AGE: {"До 18", "18-35", "35+", "Пропустить"},
        State.DISABILITY: {"Да", "Нет"},
        State.CHILDREN: {"Нет детей", "Ребёнок", "Ребёнок с ОВЗ/инвалид", "Сирота / без попечения"},
        State.INCOME: {"Малоимущие", "Не малоимущие", "Не знаю"},
        State.SITUATION: {"Инвалидность", "Пожилой, нужна помощь", "Нет жилья", "Безработица", "Насилие/угроза", "ЧС/кризис", "Беременность", "Одинокий родитель", "Многодетная семья", "Долги/кредиты", "Зависимость", "Вынужденный переезд", "Другая ситуация"},
    }
    if state in valid:
        return text in valid[state]
    return True


def advance_state(session: Session) -> None:
    order = [State.CONSENT, State.REGION, State.AGE, State.DISABILITY, State.CHILDREN, State.INCOME, State.SITUATION, State.CONTACT]
    try:
        idx = order.index(session.state)
    except ValueError:
        session.state = State.DONE
        return
    if idx + 1 < len(order):
        session.state = order[idx + 1]
    else:
        session.state = State.DONE


# ---- Endpoints ----
@app.get("/")
async def root():
    return {"message": "Социальный навигатор: используйте POST /webhook или откройте /docs"}


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/webhook", response_model=MaxReply)
async def webhook(payload: MaxMessage, x_max_token: Optional[str] = Header(default=None)):
    # Token guard (optional). If env has token set, require header.
    if MAX_BOT_TOKEN:
        if not x_max_token or x_max_token != MAX_BOT_TOKEN:
            raise HTTPException(status_code=401, detail="Unauthorized: invalid X-MAX-TOKEN")

    check_rate(payload.user_id)
    session = await get_session(payload.user_id)
    if not session:
        session = Session()
        await save_session(payload.user_id, session)
        return prompt_for_state(session.state, session.answers)

    # Handle text at current state
    text = payload.text.strip()

    if session.state == State.CONSENT:
        if text == "Нет":
            await delete_session(payload.user_id)
            return MaxReply(reply="Понимаю. Вы можете начать заново в любой момент, отправив любое сообщение.", done=True)
        elif text == "Да":
            advance_state(session)
            return prompt_for_state(session.state, session.answers)
        else:
            return prompt_for_state(session.state, session.answers)

    elif session.state == State.REGION:
        if text != "Пропустить":
            session.answers["region"] = text
        advance_state(session)
        await save_session(payload.user_id, session)
        return prompt_for_state(session.state, session.answers)

    elif session.state == State.AGE:
        if not validate_choice(session.state, text):
            return prompt_for_state(session.state, session.answers)
        if text != "Пропустить":
            session.answers["age"] = text
        advance_state(session)
        return prompt_for_state(session.state, session.answers)

    elif session.state == State.DISABILITY:
        if not validate_choice(session.state, text):
            return prompt_for_state(session.state, session.answers)
        session.answers["disability"] = text
        advance_state(session)
        await save_session(payload.user_id, session)
        return prompt_for_state(session.state, session.answers)

    elif session.state == State.CHILDREN:
        if not validate_choice(session.state, text):
            return prompt_for_state(session.state, session.answers)
        session.answers["children"] = text
        advance_state(session)
        await save_session(payload.user_id, session)
        return prompt_for_state(session.state, session.answers)

    elif session.state == State.INCOME:
        if not validate_choice(session.state, text):
            return prompt_for_state(session.state, session.answers)
        session.answers["income"] = text
        advance_state(session)
        await save_session(payload.user_id, session)
        return prompt_for_state(session.state, session.answers)

    elif session.state == State.SITUATION:
        if not validate_choice(session.state, text):
            return prompt_for_state(session.state, session.answers)
        session.answers["situation"] = text
        advance_state(session)
        await save_session(payload.user_id, session)
        return prompt_for_state(session.state, session.answers)

    elif session.state == State.CONTACT:
        contact = text.strip()
        digits = "".join(ch for ch in contact if ch.isdigit())
        if not (("@" in contact and "." in contact) or len(digits) >= 6):
            return prompt_for_state(session.state, session.answers)
        session.answers["contact"] = contact
        advance_state(session)

    if session.state == State.DONE:
        cats = map_categories(session.answers)
        rights = compose_rights(cats)
        services = compose_services_and_orgs(session.answers.get("region", ""), cats)
        safety = compose_safety()
        appeal = compose_appeal(session.answers, cats)

        lines: List[str] = []
        lines.append("Ваш статус: " + (", ".join(cats) if cats else "Нуждается в уточнении"))
        lines.append("")
        lines.append("Что вы можете получить в деньгах:")
        lines.append("- " + rights[0])
        lines.append("")
        lines.append("Какие услуги и сопровождение вам положены:")
        lines.append("- " + rights[1])
        lines.append("")
        lines.append("На что можете рассчитывать в образовании/труде/медицине:")
        lines.append("- " + rights[2])
        lines.append("")
        lines.append("Подбор конкретных услуг и организаций:")
        for s in services:
            lines.append("- " + s)
        lines.append("")
        lines.append("Безопасность и кризисные ситуации:")
        lines.append("- " + safety)
        lines.append("")
        lines.append("Шаблон обращения:")
        for line in appeal.split("\n"):
            lines.append("- " + line)
        lines.append("")
        lines.append("Как действовать дальше: соберите документы, запишитесь в МФЦ/УСЗН или подайте онлайн на Госуслугах. Навигатор поможет сформировать текст обращения.")

        await delete_session(payload.user_id)
        return MaxReply(reply="\n".join(lines), done=True)

    # Fallback
    return prompt_for_state(session.state, session.answers)
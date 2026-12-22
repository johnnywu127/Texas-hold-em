"""Telegram adapter for the Texas Hold'em calculator."""
import logging
import os
from threading import BoundedSemaphore, RLock

import telebot
from dotenv import load_dotenv
from telebot.types import InlineKeyboardButton, InlineKeyboardMarkup

from calculator import calculate_equity
from rules import MAX_OPPONENTS, MIN_OPPONENTS, RANKS, SUITS, normalize_cards, parse_manual_input
from session import Calculation, InvalidAction, Session, SessionStore, session_key

log = logging.getLogger(__name__)

HAND_RANK_NAME = {
    0: "皇家同花順", 1: "同花順", 2: "四條", 3: "葫蘆",
    4: "同花", 5: "順子", 6: "三條", 7: "兩對", 8: "一對", 9: "高牌",
}
SUIT_ICONS = {"s": "♠", "h": "♥", "d": "♦", "c": "♣"}
SIMULATIONS = 10_000


def parse_allowed_users(value: str) -> set[int]:
    if not value.strip():
        return set()
    ids = set()
    for piece in value.split(","):
        piece = piece.strip()
        if not piece.isascii() or not piece.isdecimal() or int(piece) <= 0:
            raise ValueError("ALLOWED_USERS 必須是逗號分隔的正整數 Telegram 使用者 ID。")
        ids.add(int(piece))
    return ids


def format_cards_ui(cards):
    return " ".join(card[0] + SUIT_ICONS[card[1]] for card in normalize_cards(cards))


def state_text(session):
    return (f"🃏 底牌：{format_cards_ui(''.join(session.hero)) or '尚未選擇'}\n"
            f"🎴 公牌：{format_cards_ui(''.join(session.board)) or '無'}")


def result_text(request, result):
    lines = [
        f"🃏 底牌：{format_cards_ui(request.hero)}",
        f"🎴 公牌：{format_cards_ui(request.board) or '無'}",
        f"👥 對手：{request.opponents} 人", "",
        f"獨贏：{result['win']:.2f}%",
        f"平手：{result['tie']:.2f}%",
        f"落敗：{result['loss']:.2f}%",
        f"底池權益（含平分）：{result['equity']:.2f}%", "",
        f"基於 {result['simulations']:,} 次模擬；對手手牌為均勻隨機。",
        "成牌分布（完成五張公牌後）：",
    ]
    for rank, prob in sorted(result["hand_probs"].items()):
        if prob > 0:
            lines.append(f"{HAND_RANK_NAME[rank]}：{prob:.2f}%")
    return "\n".join(lines)


def render(session: Session, result=None, error=None):
    """Return the current screen and only actions legal for its stage."""
    markup = InlineKeyboardMarkup(row_width=4)

    def button(label, action):
        return InlineKeyboardButton(label, callback_data=session.callback(action))

    text = state_text(session)
    if session.stage.endswith("_rank"):
        if session.stage == "hero_rank":
            prompt = f"請選擇第 {len(session.hero) + 1} 張底牌點數。"
        else:
            prompt = f"請選擇第 {len(session.board) + 1} 張公牌點數。"
        if session.stage == "board_rank" and len(session.board) < 3:
            prompt += " 翻牌需選完三張。"
        markup.add(*(button(rank, f"rank:{rank}") for rank in RANKS))
    elif session.stage.endswith("_suit"):
        prompt = f"請選擇 {session.current_rank} 的花色。"
        used = set(session.hero + session.board)
        markup.add(*(button(SUIT_ICONS[suit] if session.current_rank + suit not in used
                            else f"❌ {SUIT_ICONS[suit]}",
                            f"suit:{suit}" if session.current_rank + suit not in used
                            else "duplicate") for suit in SUITS))
        markup.row(button("⬅ 返回點數", "back"))
    elif session.stage in ("choose_next", "result"):
        prompt = "請選擇下一步。"
        if len(session.board) < 5:
            label = "➕ 設定三張翻牌" if not session.board else "➕ 新增下一張公牌"
            markup.row(button(label, "board"))
        markup.row(button("👥 設定對手並計算", "opponents"))
    elif session.stage == "opponents":
        prompt = f"請選擇對手人數（{MIN_OPPONENTS}～{MAX_OPPONENTS}）。"
        markup.add(*(button(f"{n} 人", f"opp:{n}")
                     for n in range(MIN_OPPONENTS, MAX_OPPONENTS + 1)), row_width=4)
        markup.row(button("⬅ 返回", "back"))
    elif session.stage == "calculating":
        return text + "\n\n⏳ 正在進行模擬…", None
    else:
        raise ValueError("Unknown session stage")

    markup.row(button("🔄 開新局", "new"))
    if result is not None:
        text = result
    if error:
        text += f"\n\n⚠️ {error}"
    return text + "\n\n" + prompt, markup


def create_bot(token: str, allowed_users=None):
    """Construct and register handlers without starting polling."""
    bot = telebot.TeleBot(token)
    allowed_users = set(allowed_users or ())
    store = SessionStore()
    lock = RLock()
    slots = BoundedSemaphore(2)
    active_users = set()

    def authorized(user_id):
        return user_id is not None and (not allowed_users or user_id in allowed_users)

    def run_calculation(request, user_id):
        with lock:
            if user_id in active_users or not slots.acquire(blocking=False):
                return False, "目前有計算進行中，請稍後重試。"
            active_users.add(user_id)
        try:
            return calculate_equity(request.hero, request.board, request.opponents,
                                    simulations=SIMULATIONS)
        except Exception as exc:
            log.error("Calculation failed: %s", type(exc).__name__)
            return False, "計算時發生系統錯誤，請稍後重試。"
        finally:
            with lock:
                active_users.remove(user_id)
                slots.release()

    def send_new(chat_id, user_id):
        key = session_key(chat_id, user_id)
        with lock:
            session = store.start(key)
            try:
                text, markup = render(session)
                sent = bot.send_message(chat_id, text, reply_markup=markup)
                session.message_id = sent.message_id
            except Exception:
                store.sessions.pop(key, None)
                raise

    def edit(session, chat_id, result=None, error=None):
        text, markup = render(session, result, error)
        bot.edit_message_text(text, chat_id, session.message_id, reply_markup=markup)

    @bot.message_handler(commands=["start", "help"])
    def welcome(message):
        user_id = getattr(message.from_user, "id", None)
        if not authorized(user_id):
            bot.reply_to(message, "⚠️ 此機器人未開放給您使用。")
            return
        markup = InlineKeyboardMarkup()
        markup.add(InlineKeyboardButton("開始互動選牌", callback_data=f"start:{user_id}"))
        bot.reply_to(message,
                     "德州撲克機率計算器 V1.1\n"
                     "輸入 /calc 或點擊按鈕開始。\n"
                     "手動格式：AhKd 3 或 AhKd 2s3s4h 3\n"
                     "對手人數：1～8 人（不含自己）。",
                     reply_markup=markup)

    @bot.message_handler(commands=["calc"])
    def start(message):
        user_id = getattr(message.from_user, "id", None)
        if authorized(user_id):
            send_new(message.chat.id, user_id)
        else:
            bot.reply_to(message, "⚠️ 此機器人未開放給您使用。")

    @bot.message_handler(content_types=["text"], func=lambda message: True)
    def manual(message):
        user_id = getattr(message.from_user, "id", None)
        if not authorized(user_id):
            return
        try:
            request = Calculation(*parse_manual_input(message.text))
        except ValueError as exc:
            bot.reply_to(message, f"⚠️ {exc}")
            return
        bot.send_chat_action(message.chat.id, "typing")
        success, result = run_calculation(request, user_id)
        bot.reply_to(message, result_text(request, result) if success else f"⚠️ {result}")

    @bot.callback_query_handler(func=lambda call: True)
    def callback(call):
        user_id = getattr(call.from_user, "id", None)

        def answer(text=None):
            bot.answer_callback_query(call.id, text=text)

        if not authorized(user_id):
            answer("權限不足。")
            return
        if not call.message or not call.data:
            answer("選單已失效，請輸入 /calc。")
            return
        chat_id = call.message.chat.id
        key = session_key(chat_id, user_id)
        if call.data == f"start:{user_id}":
            answer()
            send_new(chat_id, user_id)
            return
        if call.data.startswith("start:"):
            answer("請輸入 /calc 開啟自己的選單。")
            return

        parts = call.data.split(":", 3)
        if len(parts) != 4 or parts[0] != "p":
            answer("舊版選單已失效，請輸入 /calc。")
            return
        _, token, revision, action = parts
        with lock:
            session = store.get(key)
            if session is None or not session.accepts(token, revision, call.message.message_id):
                answer("選單已失效或不屬於你，請輸入 /calc。")
                return
            if action == "duplicate":
                answer("這張牌已經選過了。")
                return
            if action == "new":
                answer()
                send_new(chat_id, user_id)
                return
            try:
                request = session.apply(action)
            except InvalidAction as exc:
                answer(str(exc))
                return
            answer()
            try:
                edit(session, chat_id)
            except Exception as exc:
                # Avoid proceeding from a menu the user cannot see.
                store.sessions.pop(key, None)
                log.warning("Menu update failed: %s", type(exc).__name__)
                bot.send_message(chat_id, "更新選單失敗，請輸入 /calc 重新開始。")
                return
            revision_in_progress = session.revision
        if request is None:
            return

        success, result = run_calculation(request, user_id)
        with lock:
            # A new /calc may have replaced this session while calculating.
            if store.get(key) is not session or session.revision != revision_in_progress:
                return
            session.finish(success)
            try:
                edit(session, chat_id,
                     result=result_text(request, result) if success else None,
                     error=None if success else result)
            except Exception as exc:
                store.sessions.pop(key, None)
                log.warning("Result update failed: %s", type(exc).__name__)
                bot.send_message(chat_id,
                                 result_text(request, result) if success else f"⚠️ {result}")

    return bot


def main():
    load_dotenv()
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("找不到 BOT_TOKEN，請檢查 .env 檔案！")
    try:
        allowed = parse_allowed_users(os.getenv("ALLOWED_USERS", ""))
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    logging.basicConfig(level=logging.INFO)
    if not allowed:
        log.warning("ALLOWED_USERS 未設定，所有 Telegram 使用者皆可使用。")
    bot = create_bot(token, allowed)
    log.info("Telegram Texas Hold'em V1.1 started")
    bot.infinity_polling()


if __name__ == "__main__":
    main()

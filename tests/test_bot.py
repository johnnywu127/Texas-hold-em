import os
import unittest
from types import SimpleNamespace
from threading import Event, Thread
from unittest.mock import patch

from bot import create_bot, main, parse_allowed_users, render
from session import Session


class FakeBot:
    def __init__(self, token):
        self.messages = {}
        self.answers = []
        self.handlers = {}
        self.next_id = 1

    def message_handler(self, **kwargs):
        def register(fn):
            self.handlers[fn.__name__] = fn
            return fn
        return register

    def callback_query_handler(self, **kwargs):
        return self.message_handler(**kwargs)

    def send_message(self, chat_id, text, reply_markup=None):
        msg = SimpleNamespace(chat=SimpleNamespace(id=chat_id),
                              message_id=self.next_id, text=text, markup=reply_markup)
        self.messages[msg.message_id] = msg
        self.next_id += 1
        return msg

    def reply_to(self, message, text, reply_markup=None):
        return self.send_message(message.chat.id, text, reply_markup)

    def edit_message_text(self, text, chat_id, message_id, reply_markup=None):
        msg = self.messages[message_id]
        msg.text, msg.markup = text, reply_markup

    def answer_callback_query(self, call_id, text=None):
        self.answers.append(text)

    def send_chat_action(self, *_):
        pass


def message(user=1, chat=-100, text="/calc"):
    return SimpleNamespace(from_user=SimpleNamespace(id=user),
                           chat=SimpleNamespace(id=chat), text=text)


def options(markup):
    return [button.callback_data for row in markup.keyboard for button in row]


class BotTests(unittest.TestCase):
    def setUp(self):
        mock = patch("bot.telebot.TeleBot", FakeBot)
        mock.start()
        self.addCleanup(mock.stop)
        self.bot = create_bot("dummy")

    def click(self, msg, action, user=1):
        payload = next(p for p in options(msg.markup) if p.split(":", 3)[-1] == action)
        self.raw_click(msg, payload, user)
        return payload

    def raw_click(self, msg, payload, user=1):
        self.bot.handlers["callback"](SimpleNamespace(
            id="callback", from_user=SimpleNamespace(id=user), data=payload, message=msg))

    def select_hero(self, msg, user=1):
        for action in ("rank:A", "suit:h", "rank:K", "suit:d"):
            self.click(msg, action, user)

    def test_interactive_workflow_and_stale_clicks(self):
        self.bot.handlers["start"](message())
        msg = self.bot.messages[1]
        stale = self.click(msg, "rank:A")
        self.raw_click(msg, stale)
        self.assertIn("失效", self.bot.answers[-1])
        self.click(msg, "suit:h")
        self.click(msg, "rank:K")
        self.click(msg, "suit:d")
        self.click(msg, "opponents")
        actions = [p.split(":", 3)[-1] for p in options(msg.markup)]
        self.assertIn("opp:8", actions)
        self.assertNotIn("opp:9", actions)
        with patch("bot.SIMULATIONS", 20):
            self.click(msg, "opp:1")
        self.assertIn("底池權益", msg.text)
        self.assertTrue(any(p.endswith(":board") for p in options(msg.markup)))
        self.click(msg, "board")
        self.click(msg, "rank:2")
        self.click(msg, "suit:s")
        self.assertFalse(any(p.endswith(":opponents") for p in options(msg.markup)))

    def test_group_user_cannot_operate_other_users_menu(self):
        self.bot.handlers["start"](message(user=1))
        self.bot.handlers["start"](message(user=2))
        first, second = self.bot.messages[1], self.bot.messages[2]
        data = options(first.markup)[0]
        self.raw_click(first, data, user=2)
        self.assertIn("不屬於", self.bot.answers[-1])
        self.select_hero(second, user=2)
        self.assertIn("A♥ K♦", second.text)
        self.assertIn("尚未選擇", first.text)

    def test_whitelist_uses_user_id_not_group_id(self):
        bot = create_bot("dummy", {1})
        bot.handlers["start"](message(user=2, chat=1))
        self.assertIn("未開放", bot.messages[1].text)
        bot.handlers["start"](message(user=1, chat=-100))
        self.assertIn("第 1 張", bot.messages[2].text)

    def test_old_menu_after_new_session(self):
        self.bot.handlers["start"](message())
        old = self.bot.messages[1]
        payload = options(old.markup)[0]
        self.bot.handlers["start"](message())
        self.raw_click(old, payload)
        self.assertIn("失效", self.bot.answers[-1])

    def test_calculation_error_keeps_buttons_for_retry(self):
        self.bot.handlers["start"](message())
        msg = self.bot.messages[1]
        self.select_hero(msg)
        self.click(msg, "opponents")
        with patch("bot.calculate_equity", return_value=(False, "模擬失敗")):
            self.click(msg, "opp:1")
        self.assertIn("模擬失敗", msg.text)
        self.assertTrue(any(p.endswith(":opp:1") for p in options(msg.markup)))

    def test_manual_invalid_input_and_success(self):
        self.bot.handlers["manual"](message(text="AhKd xyz 3"))
        self.assertIn("無法辨識", self.bot.messages[1].text)
        with patch("bot.SIMULATIONS", 20):
            self.bot.handlers["manual"](message(text="AhKd TsJsQsKsAs 3"))
        self.assertIn("25.00%", self.bot.messages[2].text)

    def test_concurrent_calculation_rejects_same_user(self):
        entered, release = Event(), Event()

        def slow_calculation(*args, **kwargs):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("Timed out waiting for test")
            return False, "測試完成"

        with patch("bot.calculate_equity", side_effect=slow_calculation):
            worker = Thread(target=self.bot.handlers["manual"], args=(message(text="AhKd 1"),))
            worker.start()
            try:
                self.assertTrue(entered.wait(5))
                self.bot.handlers["manual"](message(text="AhKd 1"))
                self.assertIn("計算進行中", self.bot.messages[1].text)
            finally:
                release.set()
                worker.join(5)
            self.assertFalse(worker.is_alive())
        # Slot is released after a finished calculation.
        with patch("bot.SIMULATIONS", 20):
            self.bot.handlers["manual"](message(text="AhKd 1"))
        self.assertIn("底池權益", self.bot.messages[3].text)

    def test_config_validation(self):
        self.assertEqual(parse_allowed_users(" 1, 2 "), {1, 2})
        self.assertEqual(parse_allowed_users(""), set())
        for value in ("abc", "1,,3", "-1", "0"):
            with self.assertRaises(ValueError):
                parse_allowed_users(value)

    def test_main_without_token(self):
        with patch("bot.load_dotenv"), patch.dict(os.environ, {"BOT_TOKEN": ""}, clear=True):
            with self.assertRaisesRegex(SystemExit, "BOT_TOKEN"):
                main()

    def test_opponent_menu_only_1_to_8(self):
        session = Session(stage="opponents", hero=["Ah", "Kd"])
        _, markup = render(session)
        selected = [cb.split(":")[-1] for cb in options(markup) if ":opp:" in cb]
        self.assertEqual(selected, [str(n) for n in range(1, 9)])


if __name__ == "__main__":
    unittest.main()

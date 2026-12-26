import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

with patch.dict(os.environ, BOT_TOKEN='123456:offline_test', ALLOWED_USERS='1'):
    import bot


class TelegramTests(unittest.TestCase):
    def send(self, text, chat=1):
        with patch.object(bot, 'bot') as api:
            bot.evaluate_message(SimpleNamespace(chat=SimpleNamespace(id=chat), text=text))
            return api

    def test_text(self):
        api=self.send('AcAd QsJsTs2d3c 1 150 50 r=AsKs')
        msg=api.send_message.call_args.args[1]
        for part in ['25.00%', '-50.00','皇家同花順','底池權益','精確枚舉','第 1 位']:
            self.assertIn(part,msg)

    def test_legacy(self):
        self.assertEqual(bot.parse_request('AhKd 3'),('AhKd','',3,None,''))
        self.assertEqual(bot.parse_request('AhKd QsJsTs 2'),('AhKd','QsJsTs',2,None,''))

    def test_access(self):
        self.assertFalse(self.send('AsKs 2',2).send_message.called)

    def test_invalid(self):
        for t in ['AsKs 1 -5 1','AsKs 2 30 nan','AsKs 2 r=', 'AsKs 1 3']:
            with self.assertRaises(ValueError):bot.parse_request(t)

    def test_interactive(self):
        bot.init_user_state(1)
        with patch.object(bot,'bot') as api:
            bot.do_calculation(1,'AsKs','QsJs2h3d',1,True,opponent_range='AcAd')
            msg=api.send_message.call_args
            self.assertIn('12.00',msg.args[1])
            self.assertIn('next_board',msg.kwargs['reply_markup'].to_json())

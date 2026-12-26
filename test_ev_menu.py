import os
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

with patch.dict(os.environ, BOT_TOKEN='123456:offline_test', ALLOWED_USERS='1'):
    import bot


class MenuTests(unittest.TestCase):
    def setUp(self):
        api = patch.object(bot, 'bot')
        self.api = api.start()
        self.addCleanup(api.stop)
        bot.init_user_state(1)
        self.state = bot.user_states[1]
        self.state.update(hero_cards=['As','Ks'], board_cards=['Qs','Js','2h','3d'])
        bot.do_calculation(1, 'AsKs', 'QsJs2h3d', 1, True, opponent_range='AcAd', owner=7)
        msg = self.api.send_message.call_args
        self.original = msg.args[1]
        self.markup = msg.kwargs['reply_markup']
        self.open = self.key('EV 分析')

    def key(self, label):
        return next(b.callback_data for row in self.markup.keyboard for b in row
                    if b.text == label or (len(label)>1 and label in b.text))

    def press(self, label=None, data=None, owner=7):
        self.api.reset_mock()
        bot.handle_query(NS(id='x', message=NS(chat=NS(id=1),message_id=12),
                            from_user=NS(id=owner), data=data or self.key(label)))
        self.api.answer_callback_query.assert_called_once()
        if self.api.edit_message_text.called:
            msg = self.api.edit_message_text.call_args
            self.markup = msg.kwargs.get('reply_markup')
            return msg.args[0]

    def test_round_trip(self):
        with patch.object(bot,'calculate_equity',side_effect=AssertionError):
            self.press('EV 分析')
            for key in ['輸入底池','1','5','0','確認','輸入跟注','5','0','確認']:
                self.press(key)
            result = self.press('計算 EV')
            for s in ['+4.55','25.00%','27.27%','3.00:1']:
                self.assertIn(s, result)
            self.press('修改金額')
            self.assertEqual(self.press('返回牌局'),self.original)
            self.assertEqual(self.state['board_cards'],['Qs','Js','2h','3d'])
            self.press('下一張公牌')
            self.assertIsNone(self.press(data=self.open))
            self.assertEqual(self.state['stage'],'board_rank')

    def test_inputs(self):
        self.press('EV 分析')
        self.assertIsNone(self.press('計算 EV'))
        self.press('輸入底池')
        self.press('0')
        self.assertIsNone(self.press('確認'))
        for key in ['1','.','2','3']:
            self.press(key)
        self.assertIsNone(self.press('4'))
        self.press('退格')
        self.press('確認')
        self.press('輸入跟注')
        self.press('0')
        self.press('確認')
        self.assertIn('免跟注',self.press('計算 EV'))

    def test_stale(self):
        self.assertIsNone(self.press(data=self.open,owner=8))
        bot.init_user_state(1)
        self.assertIsNone(self.press(data=self.open))

    def test_change_opponents(self):
        self.press('修改對手')
        self.assertIsNone(self.press(data=self.open))
    def test_cancel_edit(self):
        for key in ['EV 分析','輸入底池','9','確認','輸入底池','2']:
            self.press(key)
        self.assertIn('底池：9', self.press('取消'))
        self.assertIn('底池：9', self.press('輸入底池'))
        self.press('2')
        self.assertIn('底池：2', self.press('確認'))

    def test_restart(self):
        self.press('開新局')
        self.assertIsNone(self.press(data=self.open))
        self.assertEqual(bot.user_states[1]['hero_cards'], [])

    def test_old_keyboard(self):
        self.assertIsNone(self.press(data='next_board'))
        self.assertIn('底池權益', self.press('EV 分析'))

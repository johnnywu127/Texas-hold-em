"""Telegram EV submenu. Only the saved equity is used, never a new deal."""
from dataclasses import dataclass, field
from secrets import token_hex

from telebot.types import InlineKeyboardButton, InlineKeyboardMarkup
from calculator import call_ev


@dataclass
class EVMenu:
    equity: float
    original: str
    owner: int | None
    token: str = field(default_factory=lambda: token_hex(6))
    page: str = 'hand'
    pot: str = ''
    call: str = ''
    draft: str = ''

    def button(self, label, action):
        return InlineKeyboardButton(label, callback_data=f'ev:{self.token}:{self.page}:{action}')

    def result_keys(self, can_deal):
        keys = InlineKeyboardMarkup(row_width=1)
        keys.add(self.button('💰 EV 分析', 'open'))
        if can_deal:
            keys.add(self.button('➕ 下一張公牌', 'next_board'))
        keys.add(self.button('👥 修改對手', 'next_opp'), self.button('🔄 開新局', 'start_interactive'))
        return keys

    def change(self, action):
        if action == 'back':
            self.page = 'hand'
        elif self.page == 'hand' and action == 'open':
            self.page = 'menu'
        elif self.page == 'result' and action == 'edit':
            self.page = 'menu'
        elif self.page == 'menu' and action in ('pot', 'call'):
            self.page, self.draft = action, ''
        elif self.page == 'menu' and action == 'calculate':
            if not self.pot or not self.call:
                raise ValueError('請先輸入底池及跟注金額。')
            self.page = 'result'
        elif self.page in ('pot', 'call'):
            self.enter(action)
        else:
            raise ValueError('請使用目前畫面上的按鈕。')

    def enter(self, action):
        if action == 'cancel':
            self.page = 'menu'
        elif action == 'ok':
            if not self.draft or self.draft.endswith('.'):
                raise ValueError('請輸入完整金額。')
            if self.page == 'pot' and float(self.draft) <= 0:
                raise ValueError('底池須大於零。')
            setattr(self, self.page, self.draft)
            self.page = 'menu'
        elif action == 'erase' and self.draft:
            self.draft = self.draft[:-1]
        elif action == '.' and '.' not in self.draft:
            self.draft = (self.draft or '0') + '.'
        elif len(action) == 1 and action in '0123456789':
            whole, dot, fraction = self.draft.partition('.')
            if (dot and len(fraction) >= 2) or (not dot and len(whole) >= 12):
                raise ValueError('最多 12 位整數與 2 位小數。')
            if self.draft == '0' and action == '0':
                raise ValueError('已輸入 0。')
            self.draft = action if self.draft == '0' else self.draft + action
        else:
            raise ValueError('請檢查輸入金額。')

    def render(self, can_deal):
        if self.page == 'hand':
            return self.original, self.result_keys(can_deal)
        keys = InlineKeyboardMarkup(row_width=3)
        btn = self.button
        text = (f'💰 EV 分析｜底池權益 {self.equity:.2f}%\n'
                f'底池：{self.pot or "未輸入"}　跟注：{self.call or "未輸入"}\n')
        if self.page in ('pot', 'call'):
            title = '底池（含對手下注，不含本次跟注）' if self.page == 'pot' else '本次需補的跟注金額'
            text += f'\n輸入{title}\n▶ {self.draft or "＿"}'
            keys.add(*(btn(d, d) for d in '123456789'))
            keys.row(btn('.', '.'), btn('0', '0'), btn('⌫ 退格', 'erase'))
            keys.row(btn('取消', 'cancel'), btn('確認', 'ok'))
        elif self.page == 'result':
            pot, call = float(self.pot), float(self.call)
            threshold, ev = call_ev(self.equity, pot, call)
            ratio = f'{pot/call:.2f}:1' if call else '免跟注'
            text += (f'\n底池賠率：{ratio}\n損益平衡權益：{threshold:.2f}%\n'
                     f'跟注 EV：{ev:+.2f}\n\n假設直接攤牌，不計抽水、邊池及後續下注。')
            keys.row(btn('修改金額', 'edit'), btn('返回牌局', 'back'))
        else:
            text += '\n底池含對手下注，不含本次跟注。'
            keys.row(btn('輸入底池', 'pot'), btn('輸入跟注', 'call'))
            keys.row(btn('計算 EV', 'calculate'), btn('返回牌局', 'back'))
        return text, keys

import os
from copy import copy
from threading import Lock
from ev_menu import EVMenu
import telebot
from dotenv import load_dotenv
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from calculator import calculate_equity, call_ev, parse_cards_string

load_dotenv()
TOKEN = os.getenv("BOT_TOKEN")
if not TOKEN:
    print("找不到 BOT_TOKEN，請檢查 .env 檔案！")
    exit(1)

ALLOWED_USERS_STR = os.getenv("ALLOWED_USERS", "")
ALLOWED_USERS = [int(u.strip()) for u in ALLOWED_USERS_STR.split(',') if u.strip()]

def is_authorized(chat_id):
    if not ALLOWED_USERS:
        return True
    return chat_id in ALLOWED_USERS

bot = telebot.TeleBot(TOKEN)

# ----------------- 常數設定 -----------------
HAND_RANK_NAME = {
    0: ("🌟", "皇家同花順 (Royal Flush)"),
    1: ("🏆", "同花順 (Straight Flush)"),
    2: ("👑", "金剛/四條 (Four of a Kind)"),
    3: ("🛥️", "葫蘆 (Full House)"),
    4: ("💧", "同花 (Flush)"),
    5: ("✨", "順子 (Straight)"),
    6: ("🥉", "三條 (Three of a Kind)"),
    7: ("🥈", "兩對 (Two Pair)"),
    8: ("🥇", "一對 (One Pair)"),
    9: ("💨", "高牌 (High Card)")
}

# 狀態管理
# user_states[chat_id] = {
#    'stage': 'hero_rank',  # 分為: hero_rank, hero_suit, board_rank, board_suit, opponents, done
#    'hero_cards': [],      # 例：['Ah', 'Kd']
#    'board_cards': [],     # 例：['2s', '3d', '4h']
#    'current_rank': None   # 暫存點選的卡牌數字
# }
user_states = {}
menu_locks = [Lock() for _ in range(64)]

def init_user_state(chat_id):
    user_states[chat_id] = {
        'stage': 'hero_rank',
        'hero_cards': [],
        'board_cards': [],
        'current_rank': None
    }

# ----------------- 鍵盤產生器 -----------------

def get_rank_markup():
    markup = InlineKeyboardMarkup(row_width=4)
    ranks = ['A', 'K', 'Q', 'J', 'T', '9', '8', '7', '6', '5', '4', '3', '2']
    buttons = [InlineKeyboardButton(r, callback_data=f"rank_{r}") for r in ranks]
    markup.add(*buttons)
    return markup

def get_suit_markup(state=None):
    markup = InlineKeyboardMarkup(row_width=4)
    suits = [('♠', 's', ' 黑桃'), ('♥', 'h', ' 紅心'), ('♦', 'd', ' 方塊'), ('♣', 'c', ' 梅花')]
    
    taken_suits = []
    if state and state.get('current_rank'):
        all_cards = state.get('hero_cards', []) + state.get('board_cards', [])
        current_rank = state['current_rank']
        taken_suits = [card[-1] for card in all_cards if card.startswith(current_rank)]
        
    buttons = []
    for icon, val, suffix in suits:
        if val in taken_suits:
            buttons.append(InlineKeyboardButton("❌ 已選", callback_data="ignore_card"))
        else:
            buttons.append(InlineKeyboardButton(icon + suffix, callback_data=f"suit_{val}"))
    markup.add(*buttons)
    return markup

def get_opponents_markup():
    markup = InlineKeyboardMarkup(row_width=3)
    buttons = [InlineKeyboardButton(f"{i} 人", callback_data=f"opp_{i}") for i in range(1, 9)]
    markup.add(*buttons)
    return markup

def get_next_step_markup():
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("➕ 新增/繼續設定公牌", callback_data="next_board"))
    markup.add(InlineKeyboardButton("👥 設定對手人數並計算", callback_data="next_opp"))
    return markup

def format_cards_ui(card_str):
    if not card_str: return ""
    return card_str.lower().replace('s', '♠').replace('h', '♥').replace('d', '♦').replace('c', '♣').upper()

def get_state_text(state):
    text = ""
    if state['hero_cards']:
        text += f"🃏 **目前底牌**: `{format_cards_ui(''.join(state['hero_cards']))}`\n"
    if state['board_cards']:
        text += f"🎴 **目前公牌**: `{format_cards_ui(''.join(state['board_cards']))}`\n"
    return text

# ----------------- 訊息處理 -----------------

@bot.message_handler(commands=['start', 'help'])
def send_welcome(message):
    if not is_authorized(message.chat.id):
        bot.reply_to(message, "⚠️ 由於系統資源限制，此機器人未開放給公眾使用。")
        return
        
    welcome_text = (
        "🎲 **德州撲克勝率計算器 (專業版)** 🎲\n\n"
        "嗨！準備好大殺四方了嗎？我們新增了**完全免打字的互動選單**！\n"
        "點擊下方按鈕，或是輸入 `/calc` 即可開始選牌。\n\n"
        "文字：`AhKd 3` 或 `AsKs QsJs2h 2 150 50 r=QQ+,AKs`\n"
        "依序是底牌、公牌、對手人數、跟注前底池（含對手下注）、跟注額。\n"
        "金額可一起省略。r= 只指定第一位對手，其餘隨機。\n"
        "QQ+ 表示 QQ 以上口袋對；AKs 同花、AKo 不同花、AsKh 指定兩張。"
    )
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("🔘 點此開始互動選牌", callback_data="start_interactive"))
    bot.reply_to(message, welcome_text, parse_mode="Markdown", reply_markup=markup)

@bot.message_handler(commands=['calc'])
def start_calc_command(message):
    chat_id = message.chat.id
    if not is_authorized(chat_id):
        return
    with menu_locks[chat_id % len(menu_locks)]:
        init_user_state(chat_id)
        bot.send_message(chat_id, "請選擇**第一張底牌**的數字：", reply_markup=get_rank_markup(), parse_mode="Markdown")

def parse_request(text):
    parts = text.split()
    opponent_range = ''
    if parts and parts[-1].lower().startswith('r='):
        opponent_range = parts.pop()[2:]
        if not opponent_range:
            raise ValueError('請提供範圍，例如 r=QQ+,AKs。')
    amounts = None
    if len(parts) in (4, 5):
        try:
            amounts = tuple(float(v) for v in parts[-2:])
        except ValueError:
            raise ValueError('請依序輸入底池與跟注金額。') from None
        call_ev(0, *amounts)
        parts = parts[:-2]
    if len(parts) not in (2, 3) or parts[-1] not in '12345678' or len(parts[-1]) != 1:
        raise ValueError('格式：底牌 [公牌] 對手人數 [底池 跟注] [r=範圍]，例如 AsKs QsJs2h 2 150 50')
    if len(parts) == 3 and len(parse_cards_string(parts[1])) not in (3,4,5):
        raise ValueError('公牌須為 3、4 或 5 張。')
    return parts[0], parts[1] if len(parts)==3 else '', int(parts[-1]), amounts, opponent_range


@bot.message_handler(func=lambda message: True)
def evaluate_message(message):
    if not is_authorized(message.chat.id):
        return
    try:
        hero, board, n, amounts, hands = parse_request(message.text)
    except ValueError as error:
        return bot.reply_to(message, str(error))
    bot.send_chat_action(message.chat.id, 'typing')
    do_calculation(message.chat.id, hero, board, n, amounts=amounts, opponent_range=hands)


# ----------------- 互動按鈕回呼處理 -----------------

@bot.callback_query_handler(func=lambda call: True)
def handle_query(call):
    chat_id = call.message.chat.id
    if not is_authorized(chat_id):
        bot.answer_callback_query(call.id, "⚠️ 權限不足。", show_alert=True)
        return
        
    # Serialize edits per chat so quick taps cannot overwrite a newer screen.
    with menu_locks[chat_id % len(menu_locks)]:
        handle_action(call, chat_id)


def handle_action(call, chat_id):
    data = call.data
    if data.startswith('ev:'):
        state = user_states.get(chat_id, {})
        panel = state.get('ev')
        _, token, page, action = (data.split(':', 3) + [''] * 3)[:4]
        if not panel or panel.token != token or panel.page != page:
            bot.answer_callback_query(call.id, '這個選單已失效，請使用最新牌局。')
            return
        if panel.owner is not None and panel.owner != call.from_user.id:
            bot.answer_callback_query(call.id, '請由本局玩家操作。')
            return
        if page == 'hand' and action in ('next_board', 'next_opp', 'start_interactive'):
            data = action
        else:
            updated = copy(panel)
            try:
                updated.change(action)
            except ValueError as error:
                bot.answer_callback_query(call.id, str(error))
                return
            text, keys = updated.render(len(state['board_cards']) < 5)
            bot.answer_callback_query(call.id)
            bot.edit_message_text(text, chat_id, call.message.message_id,
                                  parse_mode='Markdown', reply_markup=keys)
            state['ev'] = updated
            return

    elif data != "start_interactive" and user_states.get(chat_id, {}).get("ev"):
        bot.answer_callback_query(call.id, "請使用最新的結果選單。")
        return

    if data == "ignore_card":
        bot.answer_callback_query(call.id, "⚠️ 這張牌已經在牌桌上了，不能重複選喔！", show_alert=True)
        return

    bot.answer_callback_query(call.id)
    if data == "start_interactive":
        init_user_state(chat_id)
        bot.edit_message_text("請選擇**第一張底牌**的數字：", chat_id, call.message.message_id, reply_markup=get_rank_markup(), parse_mode="Markdown")
        return

    # 確保有狀態
    if chat_id not in user_states:
        init_user_state(chat_id)
        
    state = user_states[chat_id]
    if data in ("next_board", "next_opp"):
        state.pop("ev", None)

    if data.startswith("rank_"):
        rank = data.split("_")[1]
        state['current_rank'] = rank
        
        # 轉換進入選擇花色階段
        if state['stage'] == 'hero_rank':
            state['stage'] = 'hero_suit'
        elif state['stage'] == 'board_rank':
            state['stage'] = 'board_suit'
            
        text = get_state_text(state) + f"\n您選擇了數字 **{rank}**，請選擇花色："
        bot.edit_message_text(text, chat_id, call.message.message_id, reply_markup=get_suit_markup(state), parse_mode="Markdown")

    elif data.startswith("suit_"):
        suit = data.split("_")[1]
        card = state['current_rank'] + suit
        state['current_rank'] = None
        
        if state['stage'] == 'hero_suit':
            state['hero_cards'].append(card)
            if len(state['hero_cards']) == 1:
                state['stage'] = 'hero_rank'
                text = get_state_text(state) + "\n請選擇**第二張底牌**的數字："
                bot.edit_message_text(text, chat_id, call.message.message_id, reply_markup=get_rank_markup(), parse_mode="Markdown")
            elif len(state['hero_cards']) == 2:
                state['stage'] = 'choose_next'
                text = get_state_text(state) + "\n底牌選擇完畢 🎉\n接下來您要繼續設定公牌，還是直接計算勝率？"
                bot.edit_message_text(text, chat_id, call.message.message_id, reply_markup=get_next_step_markup(), parse_mode="Markdown")
                
        elif state['stage'] == 'board_suit':
            state['board_cards'].append(card)
            # 最多5張公牌
            if len(state['board_cards']) >= 5:
                state['stage'] = 'opponents'
                text = get_state_text(state) + "\n公牌已達 5 張上限！請選擇**對手人數**："
                bot.edit_message_text(text, chat_id, call.message.message_id, reply_markup=get_opponents_markup(), parse_mode="Markdown")
            else:
                state['stage'] = 'choose_next'
                text = get_state_text(state) + f"\n已加入第 {len(state['board_cards'])} 張公牌。\n接著要做什麼？"
                bot.edit_message_text(text, chat_id, call.message.message_id, reply_markup=get_next_step_markup(), parse_mode="Markdown")

    elif data == "next_board":
        state['stage'] = 'board_rank'
        card_num = len(state['board_cards']) + 1
        text = get_state_text(state) + f"\n請選擇**第 {card_num} 張公牌**的數字："
        bot.edit_message_text(text, chat_id, call.message.message_id, reply_markup=get_rank_markup(), parse_mode="Markdown")
        
    elif data == "next_opp":
        state['stage'] = 'opponents'
        text = get_state_text(state) + "\n請選擇**對手人數**："
        bot.edit_message_text(text, chat_id, call.message.message_id, reply_markup=get_opponents_markup(), parse_mode="Markdown")

    elif data.startswith("opp_"):
        opps = int(data.split("_")[1])
        hero_str = "".join(state['hero_cards'])
        board_str = "".join(state['board_cards'])
        
        text = get_state_text(state) + f"👥 **對手人數**: `{opps}`\n🔄 *正在為您計算中，請稍候...*"
        bot.edit_message_text(text, chat_id, call.message.message_id, parse_mode="Markdown")
        
        bot.send_chat_action(chat_id, 'typing')
        do_calculation(chat_id, hero_str, board_str, opps, is_interactive=True, owner=call.from_user.id)

# ----------------- 共用運算函式 -----------------

def do_calculation(chat_id, hero_str, board_str, num_opponents, is_interactive=False, amounts=None, opponent_range="", owner=None):
    success, result = calculate_equity(hero_str, board_str, num_opponents, simulations=10000, opponent_range=opponent_range)
    
    if not success:
        bot.send_message(chat_id, f"⚠️ {result}")
        return
        
    reply_msg = f"🃏 **玩家手牌**: `{format_cards_ui(hero_str)}`\n"
    if board_str:
        reply_msg += f"🎴 **公牌配置**: `{format_cards_ui(board_str)}`\n"
        
    reply_msg += f"👥 **對手人數**: `{num_opponents}` 人\n"
    reply_msg += "-------------------------\n"
    
    win_p = result['win']
    if win_p > 70: icon = "🟢" 
    elif win_p > 40: icon = "🟡"
    else: icon = "🔴"
        
    reply_msg += f"{icon} **勝率 (Win)**:  `{result['win']:.2f}%`\n"
    reply_msg += f"🤝 **平手 (Tie)**:  `{result['tie']:.2f}%`\n"
    reply_msg += f"💀 **落敗 (Loss)**: `{result['loss']:.2f}%`\n"
    method = '精確枚舉' if result['exact'] else '蒙地卡羅估算'
    reply_msg += f"底池權益（含分池）：`{result['equity']:.2f}%`\n{method}：{result['simulations']:,} 組\n"
    if opponent_range:
        reply_msg += f"第 1 位對手：`{opponent_range}`，{result['range_count']} 組；其餘隨機。\n"
    else:
        reply_msg += '對手範圍：隨機手牌。\n'
    if amounts:
        pot, call = amounts
        threshold, ev = call_ev(result['equity'], pot, call)
        ratio = f'{pot/call:.2f}:1' if call else '免跟注'
        reply_msg += (f'\n💰 底池 {pot:g}／跟注 {call:g}｜底池賠率 {ratio}\n'
                      f'損益平衡權益 {threshold:.2f}%｜跟注 EV {ev:+.2f}\n'
                      '假設直接攤牌，無抽水、邊池及後續下注。\n')
    outs = result['outs']
    if outs:
        reply_msg += (f"\n🎯 限目前落後的 {outs['samples']:,} 組，不含平手\n"
                      f"下一張反超 {outs['next']:.2f}%｜等效補牌 {outs['effective']:.2f} 張\n")
        if len(board_str.replace('10','T'))==6:
            reply_msg += f"河牌結束時勝出 {outs['river']:.2f}%\n"
        if outs['cards']:
            cards = ' '.join(format_cards_ui(c) for c in outs['cards'])
            reply_msg += f'曾反超的牌（非保證勝出）：{cards}\n'
        if not result['exact'] and outs['samples']<500:
            reply_msg += '落後樣本少，補牌估算波動較大。\n'
    elif len(board_str.replace('10','T')) in (6,8):
        reply_msg += '\n未觀察到目前落後的組合，不估算補牌。\n'
    if result['threats']:
        reply_msg += '\n⚠️ 輸給的最強對手牌型（占全部牌局，前 3 名）\n'
        for rank, prob in list(result['threats'].items())[:3]:
            reply_msg += f"{HAND_RANK_NAME[rank][1].split()[0]} {prob:.2f}%\n"

    hand_probs = result.get('hand_probs', {})
    if hand_probs:
        reply_msg += "\n-------------------------\n"
        reply_msg += "🎯 **成牌機率預測**：\n"
        for rank in sorted(hand_probs.keys()):
            prob = hand_probs[rank]
            if prob >= 0.1:
                emoji, name = HAND_RANK_NAME[rank]
                reply_msg += f"{emoji} {name}: `{prob:.1f}%`\n"
    
    if not amounts and not is_interactive:
        example = ' '.join(filter(None, [hero_str, board_str, str(num_opponents), '150 50',
                                          'r='+opponent_range if opponent_range else '']))
        reply_msg += f'\n如需 EV，複製後修改底池與跟注額：\n`{example}`\n'
    if is_interactive and chat_id in user_states:
        state = user_states[chat_id]
        state['ev'] = EVMenu(result['equity'], reply_msg, owner)
        markup = state['ev'].result_keys(len(state['board_cards']) < 5)
        bot.send_message(chat_id, reply_msg, parse_mode="Markdown", reply_markup=markup)
    else:
        bot.send_message(chat_id, reply_msg, parse_mode="Markdown")

if __name__ == '__main__':
    print("Telegram bot started with Inline Keyboards (v2)! (Press Ctrl+C to stop)")
    bot.polling(none_stop=True)
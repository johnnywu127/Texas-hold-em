import os
import telebot
from dotenv import load_dotenv
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from calculator import calculate_equity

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
    buttons = [InlineKeyboardButton(f"{i} 人", callback_data=f"opp_{i}") for i in range(1, 10)]
    markup.add(*buttons)
    return markup

def get_next_step_markup():
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("➕ 新增/繼續設定公牌", callback_data="next_board"))
    markup.add(InlineKeyboardButton("👥 設定對手人數並計算", callback_data="next_opp"))
    return markup

def get_result_markup(state):
    markup = InlineKeyboardMarkup(row_width=1)
    if len(state['board_cards']) < 5:
        markup.add(InlineKeyboardButton("➕ 繼續發下一張公牌", callback_data="next_board"))
    markup.add(InlineKeyboardButton("👥 修改對手人數重新計算", callback_data="next_opp"))
    markup.add(InlineKeyboardButton("🔄 洗牌！開新局 (重新選底牌)", callback_data="start_interactive"))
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
        "📝 *(當然，您還是可以手動輸入像 `AhKd 3` 來計算)*"
    )
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("🔘 點此開始互動選牌", callback_data="start_interactive"))
    bot.reply_to(message, welcome_text, parse_mode="Markdown", reply_markup=markup)

@bot.message_handler(commands=['calc'])
def start_calc_command(message):
    chat_id = message.chat.id
    if not is_authorized(chat_id):
        return
    init_user_state(chat_id)
    bot.send_message(chat_id, "請選擇**第一張底牌**的數字：", reply_markup=get_rank_markup(), parse_mode="Markdown")

# 保留原有的文字輸入計算
@bot.message_handler(func=lambda message: True)
def evaluate_message(message):
    if not is_authorized(message.chat.id):
        return
        
    text = message.text.strip().split()
    if len(text) == 2:
        hero_str, board_str = text[0], ""
        try: num_opponents = int(text[1])
        except ValueError: return bot.reply_to(message, "❌ 格式錯誤 (例: `AhKd 3`)")
    elif len(text) == 3:
        hero_str, board_str = text[0], text[1]
        try: num_opponents = int(text[2])
        except ValueError: return bot.reply_to(message, "❌ 格式錯誤 (例: `AhKd 2s3s4h 3`)")
    else:
        return bot.reply_to(message, "❌ 輸入格式不對哦，請參考 `/help` 的說明！\n最簡單的寫法就像這樣：`AhKd 3`")
        
    bot.send_chat_action(message.chat.id, 'typing')
    do_calculation(message.chat.id, hero_str, board_str, num_opponents)


# ----------------- 互動按鈕回呼處理 -----------------

@bot.callback_query_handler(func=lambda call: True)
def handle_query(call):
    chat_id = call.message.chat.id
    if not is_authorized(chat_id):
        bot.answer_callback_query(call.id, "⚠️ 權限不足。", show_alert=True)
        return
        
    data = call.data

    if data == "ignore_card":
        bot.answer_callback_query(call.id, "⚠️ 這張牌已經在牌桌上了，不能重複選喔！", show_alert=True)
        return

    if data == "start_interactive":
        init_user_state(chat_id)
        bot.edit_message_text("請選擇**第一張底牌**的數字：", chat_id, call.message.message_id, reply_markup=get_rank_markup(), parse_mode="Markdown")
        return

    # 確保有狀態
    if chat_id not in user_states:
        init_user_state(chat_id)
        
    state = user_states[chat_id]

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
        do_calculation(chat_id, hero_str, board_str, opps, is_interactive=True)

# ----------------- 共用運算函式 -----------------

def do_calculation(chat_id, hero_str, board_str, num_opponents, is_interactive=False):
    success, result = calculate_equity(hero_str, board_str, num_opponents, simulations=10000)
    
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
    reply_msg += f"*(基於 {result['simulations']} 次蒙地卡羅模擬)*\n"
    
    hand_probs = result.get('hand_probs', {})
    if hand_probs:
        reply_msg += "\n-------------------------\n"
        reply_msg += "🎯 **成牌機率預測**：\n"
        for rank in sorted(hand_probs.keys()):
            prob = hand_probs[rank]
            if prob >= 0.1:
                emoji, name = HAND_RANK_NAME[rank]
                reply_msg += f"{emoji} {name}: `{prob:.1f}%`\n"
    
    if is_interactive and chat_id in user_states:
        markup = get_result_markup(user_states[chat_id])
        bot.send_message(chat_id, reply_msg, parse_mode="Markdown", reply_markup=markup)
    else:
        bot.send_message(chat_id, reply_msg, parse_mode="Markdown")

if __name__ == '__main__':
    print("Telegram bot started with Inline Keyboards (v2)! (Press Ctrl+C to stop)")
    bot.polling(none_stop=True)

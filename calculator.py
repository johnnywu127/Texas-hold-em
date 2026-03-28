import re
import random
from treys import Card, Evaluator, Deck

def parse_cards_string(card_str):
    """
    將使用者輸入的字串轉換為 treys 認識的 Card 物件陣列。
    例如：'AhKd' 或 '10s jc'
    """
    # 允許使用者輸入 10 取代 T
    card_str = card_str.replace('10', 'T').upper()
    matches = re.findall(r'([2-9TJQKA])([SHDC])', card_str)
    result = []
    for rank, suit in matches:
        # treys 要求的格式為大寫的數字/字母 (Rank) 加上小寫的花色 (Suit)
        treys_string = rank + suit.lower()
        result.append(Card.new(treys_string))
    return result

def calculate_equity(hero_str, board_str, num_opponents, simulations=10000):
    evaluator = Evaluator()
    try:
        hero_cards = parse_cards_string(hero_str)
        board_cards = parse_cards_string(board_str)
        
        if len(hero_cards) != 2:
            return False, "底牌必須剛好 2 張，例如 'AhKd' (A紅心 K方塊)，請檢查花色如 s(黑桃), h(紅心), d(方塊), c(梅花)。"
            
        if len(board_cards) not in [0, 3, 4, 5]:
            return False, "公牌數量錯誤！必須是 0 張、3 張(翻牌)、4 張(轉牌) 或 5 張(河牌)。"
            
        if num_opponents < 1 or num_opponents > 8:
            return False, "對手人數必須在 1 到 8 人之間。"
            
        # 建立完整的牌局並扣除已知牌
        full_deck = Deck().GetFullDeck()
        known_cards = hero_cards + board_cards
        
        for c in known_cards:
            if c in full_deck:
                full_deck.remove(c)
            else:
                return False, "輸入了重複的或無法辨識的牌，請檢查您的輸入！"
                
        wins = 0
        ties = 0
        losses = 0
        hand_class_counts = {i: 0 for i in range(10)}
        
        cards_to_deal_board = 5 - len(board_cards)
        cards_for_opponents = 2 * num_opponents
        total_to_draw = cards_to_deal_board + cards_for_opponents
        
        # 進行蒙地卡羅模擬
        for _ in range(simulations):
            # 一次抽出所有需要的牌，速度最快
            drawn = random.sample(full_deck, total_to_draw)
            
            sim_board = list(board_cards)
            if cards_to_deal_board > 0:
                sim_board.extend(drawn[:cards_to_deal_board])
                
            opp_cards_pool = drawn[cards_to_deal_board:]
            
            hero_score = evaluator.evaluate(sim_board, hero_cards)
            hand_class_counts[evaluator.get_rank_class(hero_score)] += 1
            best_opp_score = 9999
            
            # 使用 treys: 分數越「小」，牌型越「大」
            for i in range(num_opponents):
                opp = [opp_cards_pool[i*2], opp_cards_pool[i*2+1]]
                score = evaluator.evaluate(sim_board, opp)
                if score < best_opp_score:
                    best_opp_score = score
            
            if hero_score < best_opp_score:
                wins += 1
            elif hero_score == best_opp_score:
                ties += 1
            else:
                losses += 1
                
        win_rate = (wins / simulations) * 100
        tie_rate = (ties / simulations) * 100
        loss_rate = (losses / simulations) * 100
        
        hand_probs = {}
        for rank_class, count in hand_class_counts.items():
            hand_probs[rank_class] = (count / simulations) * 100
            
        return True, {
            "win": win_rate,
            "tie": tie_rate,
            "loss": loss_rate,
            "simulations": simulations,
            "hand_probs": hand_probs
        }
    except Exception as e:
        return False, f"計算時發生系統錯誤：{str(e)}"

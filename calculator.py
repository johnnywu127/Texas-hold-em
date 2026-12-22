"""Pure Monte Carlo calculation, independent of the Telegram interface."""
import random

from treys import Card, Deck, Evaluator

from rules import MAX_OPPONENTS, MIN_OPPONENTS, VALID_BOARD_COUNTS, normalize_cards, valid_opponents


def parse_cards_string(card_str):
    return [Card.new(card) for card in normalize_cards(card_str)]


def calculate_equity(hero_str, board_str, num_opponents, simulations=10000, *, rng=None):
    """Estimate outright wins, ties, losses, split-pot equity, and final hands.

    Opponents are dealt uniformly random hands from the remaining deck.
    Optional rng supports reproducible tests. Results are percentages.
    """
    try:
        hero_cards = parse_cards_string(hero_str)
        board_cards = parse_cards_string(board_str)
    except ValueError as exc:
        return False, str(exc)

    if len(hero_cards) != 2:
        return False, "底牌必須剛好 2 張，例如 AhKd。"
    if len(board_cards) not in VALID_BOARD_COUNTS:
        return False, "公牌必須是 0、3、4 或 5 張。"
    if not valid_opponents(num_opponents):
        return False, f"對手人數必須在 {MIN_OPPONENTS} 到 {MAX_OPPONENTS} 人之間。"
    if type(simulations) is not int or simulations <= 0:
        return False, "模擬次數必須是正整數。"

    known = set(hero_cards + board_cards)
    if len(known) != len(hero_cards) + len(board_cards):
        return False, "輸入了重複的牌，請檢查您的輸入！"

    evaluator = Evaluator()
    # Copy/filter instead of mutating Treys' cached full deck.
    full_deck = [card for card in Deck().GetFullDeck() if card not in known]
    draw_board = 5 - len(board_cards)
    total_draw = draw_board + 2 * num_opponents
    sample = (rng if rng is not None else random).sample

    wins = ties = losses = 0
    pot_share = 0.0
    hand_counts = dict.fromkeys(range(10), 0)

    for _ in range(simulations):
        drawn = sample(full_deck, total_draw)
        sim_board = board_cards + drawn[:draw_board]
        pool = drawn[draw_board:]
        hero_score = evaluator.evaluate(sim_board, hero_cards)
        hand_counts[evaluator.get_rank_class(hero_score)] += 1
        scores = [
            evaluator.evaluate(sim_board, pool[i * 2 : i * 2 + 2])
            for i in range(num_opponents)
        ]
        best = min(scores)  # Lower scores are stronger.

        if hero_score < best:
            wins += 1
            pot_share += 1
        elif hero_score == best:
            ties += 1
            pot_share += 1 / (1 + scores.count(hero_score))
        else:
            losses += 1

    scale = 100 / simulations
    return True, {
        "win": wins * scale,
        "tie": ties * scale,
        "loss": losses * scale,
        "equity": pot_share * scale,
        "simulations": simulations,
        "hand_probs": {rank: count * scale for rank, count in hand_counts.items()},
    }

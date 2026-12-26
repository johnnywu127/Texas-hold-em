import math
import random
import re
from collections import Counter
from itertools import combinations, permutations

from treys import Card, Deck, Evaluator

RANKS = '23456789TJQKA'
DECK = tuple(Deck.GetFullDeck())
EVAL = Evaluator()


def parse_cards_string(card_str):
    text = ''.join(card_str.split()).upper().replace('10', 'T')
    if not re.fullmatch(r'(?:[2-9TJQKA][SHDC])*', text):
        raise ValueError('牌面格式錯誤，例如 AsKh、10sJd。')
    return [Card.new(text[i]+text[i+1].lower()) for i in range(0,len(text),2)]


def range_combos(text, known):
    """Uniform physical combinations, with overlapping classes counted once."""
    if len(text) > 120:
        raise ValueError('範圍過長。')
    combos = set()
    for token in text.upper().split(','):
        if len(token) == 4:
            a, b = parse_cards_string(token)
            if a == b:
                raise ValueError('對手手牌重複。')
            combos.add(tuple(sorted((a,b))))
            continue
        m = re.fullmatch(r'([2-9TJQKA])([2-9TJQKA])([SO+]?)', token)
        if not m:
            raise ValueError('範圍格式：QQ+,AKs,AQo 或 AsKh。')
        a,b,kind = m.groups()
        if (a == b and kind in ('S','O')) or (a != b and kind == '+'):
            raise ValueError('只有口袋對可加 +，口袋對不能指定同花或不同花。')
        for rank in (RANKS[RANKS.index(a):] if kind == '+' else a):
            for x in 'shdc':
                for y in 'shdc':
                    if (x == y and (a == b or kind == 'O')) or (x != y and kind == 'S'):
                        continue
                    cards = (Card.new(rank+x), Card.new((rank if kind=='+' else b)+y))
                    combos.add(tuple(sorted(cards)))
    legal = [p for p in sorted(combos) if not set(known).intersection(p)]
    if not legal:
        raise ValueError('範圍與已知牌衝突，沒有可用組合。')
    return legal


def call_ev(equity, pot, call):
    """Pot includes all bets before our call. No rake, side pots or future bets."""
    if not (0 <= equity <= 100 and pot > 0 and call >= 0 and math.isfinite(pot+call)):
        raise ValueError('底池須為正數，跟注金額不可為負數。')
    total = pot + call
    return call/total*100, equity/100*total-call


def deals(deck, combos, n, missing, trials, rng):
    if n == 1 and missing == 0:
        for pair in combos or combinations(deck,2):
            yield [list(pair)], []
        return
    if n == 1 and len(combos) == 1 and missing <= 2:
        for runout in permutations([c for c in deck if c not in combos[0]], missing):
            yield [list(combos[0])], list(runout)
        return
    for _ in range(trials):
        first = rng.choice(combos) if combos else None
        pool = [c for c in deck if c not in first] if first else deck
        draw = rng.sample(pool, missing+2*(n-int(bool(first))))
        hands = [list(first)] if first else []
        hands.extend(draw[i:i+2] for i in range(missing,len(draw),2))
        yield hands,draw[:missing]


def calculate_equity(hero_str, board_str, num_opponents, simulations=10000,
                     opponent_range='', rng=None):
    try:
        hero = parse_cards_string(hero_str)
        board = parse_cards_string(board_str)
        known = hero + board
        if len(hero)!=2 or len(board) not in (0,3,4,5):
            raise ValueError('底牌須 2 張；公牌須 0、3、4 或 5 張。')
        if len(set(known)) != len(known):
            raise ValueError('重複的牌。')
        if not 1 <= num_opponents <= 8 or simulations < 1:
            raise ValueError('對手須為 1 至 8 人，模擬次數須為正。')
        combos = range_combos(opponent_range, known) if opponent_range else []
    except ValueError as error:
        return False, str(error)
    deck = [c for c in DECK if c not in known]
    missing = 5-len(board)
    track = missing in (1,2)
    if track:
        current = EVAL.evaluate(board,hero)
    wins = ties = behind = recovered = 0
    share = 0.0
    classes, threats, hits, seen = Counter(), Counter(), Counter(), Counter()
    for hands, runout in deals(deck, combos, num_opponents, missing, simulations, rng or random):
        final = board+runout
        score = EVAL.evaluate(final,hero)
        scores = [EVAL.evaluate(final,h) for h in hands]
        best = min(scores)
        classes[EVAL.get_rank_class(score)] += 1
        if score < best:
            wins += 1
            share += 1
        elif score == best:
            ties += 1
            share += 1/(1+scores.count(best))
        else:
            threats[EVAL.get_rank_class(best)] += 1
        # Conditional outs: count only deals currently behind, not ties or redraws.
        if track and any(EVAL.evaluate(board,h)<current for h in hands):
            behind += 1
            recovered += score < best
            card = runout[0]
            seen[card] += 1
            if missing == 1:
                ahead = score < best
            else:
                turn = board+[card]
                ahead = EVAL.evaluate(turn,hero)<min(EVAL.evaluate(turn,h) for h in hands)
            if ahead:
                hits[card] += 1
    total = sum(classes.values())
    outs = None
    if behind:
        p = sum(hits.values())/behind
        outs = dict(next=p*100, river=100*recovered/behind, samples=behind,
                    effective=p*(len(deck)-2*num_opponents),
                    cards={Card.int_to_str(c):100*k/seen[c] for c,k in hits.most_common()})
    return True, dict(win=100*wins/total, tie=100*ties/total, loss=100*sum(threats.values())/total,
                      equity=100*share/total, simulations=total, outs=outs,
                      exact=num_opponents==1 and (not missing or (len(combos)==1 and missing<=2)),
                      hand_probs={k:100*classes[k]/total for k in range(10)},
                      threats={k:100*v/total for k,v in threats.most_common()},
                      range_count=len(combos))

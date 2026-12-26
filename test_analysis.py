import unittest
import random
from calculator import calculate_equity, call_ev, range_combos, parse_cards_string


class Analysis(unittest.TestCase):
    def calc(self, hero, board, n=1, **kw):
        ok, result = calculate_equity(hero, board, n, 500, rng=random.Random(42), **kw)
        self.assertTrue(ok, result)
        return result

    def test_split(self):
        r = self.calc('2c3d', 'AsKsQsJsTs', 2)
        self.assertAlmostEqual(r['equity'], 100/3)
        self.assertEqual(r['tie'], 100)
        self.assertIsNone(r['outs'])

    def test_nuts(self):
        r = self.calc('AsKs', 'QsJsTs2d3c')
        self.assertEqual(r['equity'], 100)
        self.assertEqual(r['threats'], {})
        self.assertEqual(r['hand_probs'][0], 100)

    def test_range(self):
        for text, count in [('AA',6),('AKs',4),('AKo',12),('AK',16),('QQ+,AKs,AA',22),('AsKh',1)]:
            self.assertEqual(len(range_combos(text, [])), count)
        self.assertEqual(len(range_combos('AA',parse_cards_string('AsKh'))),3)
        for text in ['AsKh','AAs','bad','AKs+']:
            self.assertFalse(calculate_equity('AsKs','',1,10,opponent_range=text)[0])

    def test_outs(self):
        r = self.calc('AsKs','QsJs2h3d',opponent_range='AcAd')
        self.assertEqual(set(r['outs']['cards']),set('2s 3s 4s 5s 6s 7s 8s 9s Ts Th Td Tc'.split()))
        self.assertAlmostEqual(r['outs']['effective'],12)
        self.assertAlmostEqual(r['outs']['next'],1200/44)

    def test_loss(self):
        r = self.calc('AcAd','QsJsTs2d3c',opponent_range='AsKs')
        self.assertEqual(r['threats'], {0:100})
        self.assertEqual(r['loss'],100)

    def test_flop(self):
        r = self.calc('AhKd','2s3s4c',2)
        self.assertAlmostEqual(sum(r['threats'].values()),r['loss'])
        self.assertAlmostEqual(sum(r['hand_probs'].values()),100)
        self.assertAlmostEqual(r['win']+r['loss']+r['tie'],100)
        self.assertLessEqual(r['win'],r['equity'])

    def test_ev(self):
        self.assertEqual(call_ev(25,150,50),(25,0))
        self.assertEqual(call_ev(50,150,50),(25,50))
        for bad in [-1,float('nan'),float('inf')]:
            with self.assertRaises(ValueError): call_ev(50,150,bad)

    def test_invalid(self):
        for hero, board, n in [('AsAs','',1),('AsKs!','',1),('AsKs','AsQsJs',1),('AsKs','2h',1),('AsKs','',9)]:
            self.assertFalse(calculate_equity(hero,board,n,10)[0])

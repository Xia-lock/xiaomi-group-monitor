import copy
import json
import unittest
from pathlib import Path
from xiaomi_group_monitor.investment_model import build_deep_investment_model

ROOT = Path(__file__).resolve().parents[1]

class QuarterRolloverTests(unittest.TestCase):
    def test_missing_phone_mix_does_not_invent_composite_or_hide_known_risk(self):
        config = json.loads((ROOT / 'config/watchlist.json').read_text())
        config['investment_model'] = json.loads((ROOT / 'config/investment_model_v2.json').read_text())
        f = config['manual_financial_snapshot']
        f.update(period='2026 Q3', premium_smartphone_mix_china_pct=None,
                 smartphone_gross_margin_pct=9.2,
                 smart_ev_ai_new_initiatives_operating_loss_q1_rmb_billion=3.1,
                 smart_ev_ai_new_initiatives_operating_loss_prior_rmb_billion=2.6,
                 smart_ev_comparison_period='2026 Q2',
                 smart_ev_ai_new_initiatives_operating_loss_rmb_billion=2.9,
                 operating_cash_flow_rmb_billion=-23.0344)
        result = build_deep_investment_model(config, {}, {}, [], [], [], 'ok',1.08,'ok')
        self.assertIsNone(result['composite_score'])
        self.assertIsNone(result['pillars']['core_devices']['score'])
        self.assertIsNotNone(result['risk_score'])
        self.assertEqual(f['smart_ev_ai_new_initiatives_operating_loss_q1_rmb_billion'],3.1)
        notes=' '.join(result['pillars']['ev_manufacturing']['notes'])
        self.assertIn('2026 Q2',notes)
        self.assertIn('扩大',notes)
        self.assertNotIn('收窄',notes)
        self.assertTrue(any('现金流' in a['title'] for a in result['alerts']))
        self.assertFalse(any('Q2手机毛利8.5%' in n for n in result['pillars']['supply_chain']['notes']))

if __name__=='__main__': unittest.main()

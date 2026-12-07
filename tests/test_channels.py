import json
import os
import tempfile
import unittest

from menu_margin.channels import Channel, load_channels


class BreakdownTests(unittest.TestCase):
    def test_dine_in_splits_vat_and_card_fee(self):
        dine_in = Channel("dine_in", "Dine-in", commission_pct=0.0, packaging_cost=0.0, payment_fee_pct=2.5)
        parts = dine_in.breakdown(114.0)
        self.assertAlmostEqual(parts["food_ex_vat"], 100.0)
        self.assertAlmostEqual(parts["vat"], 14.0)
        self.assertAlmostEqual(parts["payment_fee"], 2.85)
        self.assertAlmostEqual(parts["net"], 97.15)

    def test_delivery_commission_on_food_value(self):
        delivery = Channel("delivery", "Delivery app", commission_pct=20.0, packaging_cost=9.0)
        parts = delivery.breakdown(114.0)
        self.assertAlmostEqual(parts["commission"], 20.0)  # 20% of 100, not of 114
        self.assertAlmostEqual(parts["net"], 100.0 - 20.0 - 9.0)

    def test_commission_on_total_when_contract_says_so(self):
        channel = Channel("d", "D", commission_pct=20.0, commission_base="total_incl_vat")
        self.assertAlmostEqual(channel.breakdown(114.0)["commission"], 22.8)

    def test_packaging_is_a_fixed_cost_per_order(self):
        with_packaging = Channel("d", "D", commission_pct=10.0, packaging_cost=9.0)
        without = Channel("d", "D", commission_pct=10.0, packaging_cost=0.0)
        for price in (57.0, 570.0):
            self.assertAlmostEqual(with_packaging.net_revenue(price), without.net_revenue(price) - 9.0)
            self.assertAlmostEqual(with_packaging.breakdown(price)["packaging"], 9.0)

    def test_price_must_be_positive(self):
        with self.assertRaises(ValueError):
            Channel("d", "D").breakdown(0)

    def test_invalid_commission(self):
        with self.assertRaises(ValueError):
            Channel("d", "D", commission_pct=100)

    def test_invalid_commission_base(self):
        with self.assertRaises(ValueError):
            Channel("d", "D", commission_base="somewhere")


class LoadChannelsTests(unittest.TestCase):
    def test_roundtrip(self):
        payload = {
            "dine_in": {"label": "Dine-in", "payment_fee_pct": 2.5},
            "delivery": {"label": "Delivery app", "commission_pct": 22, "packaging_cost": 9},
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "channels.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(payload, fh)
            channels = load_channels(path)
        by_key = {c.key: c for c in channels}
        self.assertEqual(by_key["delivery"].commission_pct, 22.0)
        self.assertEqual(by_key["dine_in"].vat_pct, 14.0)

    def test_empty_file_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "channels.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("{}")
            with self.assertRaises(ValueError):
                load_channels(path)


if __name__ == "__main__":
    unittest.main()

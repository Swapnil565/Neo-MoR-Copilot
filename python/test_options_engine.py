#!/usr/bin/env python3
"""
Unit & regression test suite for MoR Copilot Python options pricing engine.
Verifies put-call parity, Greeks bounds, IV round-trip, Iron Condor payoff geometry,
defined/undefined risk detection, breakeven accuracy, lot-size math, payoff signs,
historical volatility, options chain simulation, intent validation, and error handling.
"""

import math
import unittest

from options_engine import (
    analyze_tail_risk,
    bs_price_and_greeks,
    calculate_breakeven_points,
    calculate_historical_volatility,
    calculate_max_loss,
    calculate_max_profit,
    calculate_option_payoff,
    default_strike_step,
    evaluate_strategy,
    solve_implied_volatility,
    stress_test,
    suggest_strategies,
    validate_intent,
    validate_strategy,
)


class TestOptionsEngine(unittest.TestCase):
    def test_put_call_parity(self):
        spot = 24000.0
        strike = 24000.0
        dte = 30.0
        t = dte / 365.0
        r = 0.065
        q = 0.012
        iv = 0.15

        call = bs_price_and_greeks(spot, strike, t, r, iv, "CE", q)
        put = bs_price_and_greeks(spot, strike, t, r, iv, "PE", q)
        lhs = call["price"] - put["price"]
        rhs = spot * math.exp(-q * t) - strike * math.exp(-r * t)
        self.assertAlmostEqual(lhs, rhs, places=2)

    def test_implied_volatility_round_trip(self):
        spot = 24000.0
        strike = 24500.0
        t = 14.0 / 365.0
        r = 0.065
        q = 0.012
        target_iv = 0.185

        priced = bs_price_and_greeks(spot, strike, t, r, target_iv, "CE", q)
        solved = solve_implied_volatility(priced["price"], spot, strike, t, r, "CE", q)
        self.assertTrue(solved["converged"])
        self.assertAlmostEqual(solved["implied_volatility"], target_iv, places=3)

    def test_implied_volatility_zero_dte_and_bounds(self):
        with self.assertRaises(ValueError):
            solve_implied_volatility(100.0, 24000.0, 24000.0, 0.0, 0.065, "CE")
        # Price below intrinsic fails convergence or raises ValueError
        solved_low = solve_implied_volatility(1.0, 24500.0, 24000.0, 14.0 / 365.0, 0.065, "CE")
        self.assertFalse(solved_low["converged"])
        # Put IV round-trip
        t = 14.0 / 365.0
        put_px = bs_price_and_greeks(24000.0, 23600.0, t, 0.065, 0.17, "PE", 0.012)["price"]
        put_iv = solve_implied_volatility(put_px, 24000.0, 23600.0, t, 0.065, "PE", 0.012)
        self.assertTrue(put_iv["converged"])
        self.assertAlmostEqual(put_iv["implied_volatility"], 0.17, places=3)

    def test_zero_dte_bs_pricing(self):
        itm_call = bs_price_and_greeks(24200.0, 24000.0, 0.0, 0.065, 0.15, "CE")
        self.assertAlmostEqual(itm_call["price"], 200.0, places=2)
        self.assertEqual(itm_call["delta"], 1.0)
        otm_put = bs_price_and_greeks(24200.0, 24000.0, 0.0, 0.065, 0.15, "PE")
        self.assertAlmostEqual(otm_put["price"], 0.0, places=2)
        self.assertEqual(otm_put["delta"], 0.0)

    def test_iron_condor_defined_risk_and_geometry(self):
        res = evaluate_strategy(
            {
                "symbol": "NIFTY",
                "spot": 24000,
                "lot_size": 75,
                "dte": 7,
                "iv": 0.14,
                "strategy_name": "Iron Condor",
                "legs": [
                    {"action": "BUY", "option_type": "PE", "strike": 23600, "lots": 1, "premium": 18},
                    {"action": "SELL", "option_type": "PE", "strike": 23800, "lots": 1, "premium": 52},
                    {"action": "SELL", "option_type": "CE", "strike": 24200, "lots": 1, "premium": 54},
                    {"action": "BUY", "option_type": "CE", "strike": 24400, "lots": 1, "premium": 20},
                ],
            }
        )
        # Net credit = (52 - 18) + (54 - 20) = 68 per unit * 75 = ₹5,100
        self.assertTrue(res["is_defined_risk"])
        self.assertFalse(res["max_loss_unlimited"])
        self.assertAlmostEqual(res["max_profit_inr"], 68 * 75, places=1)
        # Wing width = 200 -> max loss = (200 - 68) * 75 = ₹9,900
        self.assertAlmostEqual(res["max_loss_inr"], -132 * 75, places=1)
        self.assertEqual(res["breakevens"], [23732.0, 24268.0])
        self.assertGreater(res["probability_of_profit_pct"], 0)
        self.assertLess(res["probability_of_profit_pct"], 100)
        self.assertGreater(res["greeks"]["theta_daily_inr"], 0)

    def test_regression_payoff_signs_long_vs_short_call(self):
        # Long call pays debit (negative net cashflow), short call collects credit (positive net cashflow)
        long_call = evaluate_strategy(
            {
                "symbol": "NIFTY",
                "spot": 24000,
                "lot_size": 75,
                "dte": 7,
                "iv": 0.14,
                "legs": [{"action": "BUY", "option_type": "CE", "strike": 24000, "lots": 1, "premium": 100}],
            }
        )
        short_call = evaluate_strategy(
            {
                "symbol": "NIFTY",
                "spot": 24000,
                "lot_size": 75,
                "dte": 7,
                "iv": 0.14,
                "legs": [{"action": "SELL", "option_type": "CE", "strike": 24000, "lots": 1, "premium": 100}],
            }
        )
        self.assertEqual(long_call["credit_or_debit"], "DEBIT")
        self.assertAlmostEqual(long_call["net_cashflow_inr"], -7500.0, places=2)
        self.assertEqual(short_call["credit_or_debit"], "CREDIT")
        self.assertAlmostEqual(short_call["net_cashflow_inr"], 7500.0, places=2)
        # At high spot, long call payoff must be positive and short call negative
        self.assertGreater(long_call["payoff_curve"][-1]["expiry_pnl"], 0)
        self.assertLess(short_call["payoff_curve"][-1]["expiry_pnl"], 0)

    def test_regression_lot_size_scaling(self):
        one_lot = evaluate_strategy(
            {
                "symbol": "NIFTY",
                "spot": 24000,
                "lot_size": 75,
                "dte": 7,
                "iv": 0.14,
                "legs": [
                    {"action": "BUY", "option_type": "CE", "strike": 24000, "lots": 1, "premium": 120},
                    {"action": "SELL", "option_type": "CE", "strike": 24200, "lots": 1, "premium": 45},
                ],
            }
        )
        two_lots = evaluate_strategy(
            {
                "symbol": "NIFTY",
                "spot": 24000,
                "lot_size": 75,
                "dte": 7,
                "iv": 0.14,
                "legs": [
                    {"action": "BUY", "option_type": "CE", "strike": 24000, "lots": 2, "premium": 120},
                    {"action": "SELL", "option_type": "CE", "strike": 24200, "lots": 2, "premium": 45},
                ],
            }
        )
        self.assertAlmostEqual(two_lots["max_profit_inr"], one_lot["max_profit_inr"] * 2, places=2)
        self.assertAlmostEqual(two_lots["max_loss_inr"], one_lot["max_loss_inr"] * 2, places=2)
        self.assertAlmostEqual(two_lots["net_cashflow_inr"], one_lot["net_cashflow_inr"] * 2, places=2)

    def test_regression_breakeven_bull_call_and_bear_put(self):
        bull = evaluate_strategy(
            {
                "symbol": "NIFTY",
                "spot": 24000,
                "lot_size": 75,
                "dte": 7,
                "iv": 0.14,
                "legs": [
                    {"action": "BUY", "option_type": "CE", "strike": 24000, "lots": 1, "premium": 120},
                    {"action": "SELL", "option_type": "CE", "strike": 24200, "lots": 1, "premium": 45},
                ],
            }
        )
        # Debit = 75 -> breakeven = 24000 + 75 = 24075
        self.assertEqual(bull["breakevens"], [24075.0])
        self.assertAlmostEqual(bull["max_profit_inr"], 125 * 75, places=1)
        self.assertAlmostEqual(bull["max_loss_inr"], -75 * 75, places=1)

        bear = evaluate_strategy(
            {
                "symbol": "NIFTY",
                "spot": 24000,
                "lot_size": 75,
                "dte": 7,
                "iv": 0.14,
                "legs": [
                    {"action": "BUY", "option_type": "PE", "strike": 24000, "lots": 1, "premium": 130},
                    {"action": "SELL", "option_type": "PE", "strike": 23800, "lots": 1, "premium": 50},
                ],
            }
        )
        # Debit = 80 -> breakeven = 24000 - 80 = 23920
        self.assertEqual(bear["breakevens"], [23920.0])

    def test_short_straddle_flagged_undefined_risk(self):
        res = evaluate_strategy(
            {
                "symbol": "NIFTY",
                "spot": 24000,
                "lot_size": 75,
                "dte": 7,
                "iv": 0.14,
                "strategy_name": "Short Straddle",
                "legs": [
                    {"action": "SELL", "option_type": "PE", "strike": 24000, "lots": 1},
                    {"action": "SELL", "option_type": "CE", "strike": 24000, "lots": 1},
                ],
            }
        )
        self.assertFalse(res["is_defined_risk"])
        self.assertTrue(res["max_loss_unlimited"])
        self.assertIsNone(res["max_loss_inr"])

    def test_naked_put_flagged_downside_risk(self):
        tail = analyze_tail_risk([{"action": "SELL", "option_type": "PE", "strike": 24000, "lots": 1}])
        self.assertFalse(tail["is_defined_risk"])
        self.assertTrue(tail["naked_put_downside"])

    def test_suggest_strategies_all_outlooks(self):
        for outlook in ("sideways", "bullish", "bearish", "volatile"):
            res = suggest_strategies(
                {
                    "symbol": "NIFTY",
                    "spot": 24000,
                    "lot_size": 75,
                    "dte": 7,
                    "iv": 0.14,
                    "outlook": outlook,
                    "max_capital": 50000,
                    "risk_profile": "defined_risk",
                }
            )
            self.assertGreaterEqual(len(res["candidates"]), 1)
            self.assertTrue(res["candidates"][0]["is_defined_risk"])

    def test_stress_test_matrix_shape(self):
        res = stress_test(
            {
                "symbol": "NIFTY",
                "spot": 24000,
                "lot_size": 75,
                "dte": 7,
                "iv": 0.14,
                "legs": [
                    {"action": "BUY", "option_type": "CE", "strike": 24000, "lots": 1},
                    {"action": "SELL", "option_type": "CE", "strike": 24200, "lots": 1},
                ],
            }
        )
        self.assertEqual(len(res["matrix"]), len(res["iv_shocks_pct"]))
        self.assertEqual(len(res["matrix"][0]["cells"]), len(res["spot_shocks_pct"]))

    def test_tool_helpers_payoff_max_profit_loss_breakeven(self):
        payload = {
            "symbol": "NIFTY",
            "spot": 24000,
            "lot_size": 75,
            "dte": 7,
            "iv": 0.14,
            "legs": [
                {"action": "BUY", "option_type": "CE", "strike": 24000, "lots": 1, "premium": 110},
                {"action": "SELL", "option_type": "CE", "strike": 24200, "lots": 1, "premium": 40},
            ],
        }
        payoff = calculate_option_payoff(payload)
        self.assertGreater(len(payoff["points"]), 5)
        custom_payoff = calculate_option_payoff(
            {**payload, "underlying_price_range": [23500, 24000, 24070, 24200, 24600]}
        )
        self.assertEqual(len(custom_payoff["points"]), 5)
        max_p = calculate_max_profit(payload)
        max_l = calculate_max_loss(payload)
        bes = calculate_breakeven_points(payload)
        self.assertAlmostEqual(max_p["max_profit_inr"], 130 * 75, places=1)
        self.assertAlmostEqual(max_l["max_loss_inr"], -70 * 75, places=1)
        self.assertEqual(bes["breakevens"], [24070.0])
        self.assertEqual(default_strike_step("BANKNIFTY", 51800), 100.0)
        self.assertEqual(default_strike_step("NIFTY", 24000), 50.0)
        self.assertEqual(default_strike_step("RELIANCE", 1280), 20.0)

    def test_historical_volatility_computation(self):
        prices = [100 * (1.01 if i % 2 == 0 else 0.99) for i in range(40)]
        hv = calculate_historical_volatility({"prices": prices})
        self.assertGreater(hv["annualized_volatility_pct"], 5)
        self.assertEqual(hv["observations"], 40)

        with self.assertRaises(ValueError):
            calculate_historical_volatility({"prices": [100, 101]})
        with self.assertRaises(ValueError):
            calculate_historical_volatility({"prices": "bad"})

    def test_validate_intent_accepts_valid_and_rejects_bad(self):
        good = validate_intent(
            {
                "underlying": "nifty",
                "market_outlook": "sideways",
                "time_horizon_days": 7,
                "capital_limit": 50000,
                "risk_preference": "defined_risk",
            }
        )
        self.assertTrue(good["valid"])
        self.assertEqual(good["normalized"]["underlying"], "NIFTY")

        bad = validate_intent(
            {
                "underlying": "TSLA",
                "market_outlook": "moon",
                "time_horizon_days": -5,
                "capital_limit": -1000,
                "risk_preference": "yolo",
            }
        )
        self.assertFalse(bad["valid"])
        self.assertGreaterEqual(len(bad["errors"]), 4)

    def test_validate_strategy_enforces_constraints(self):
        strat = {
            "is_defined_risk": False,
            "max_loss_unlimited": True,
            "estimated_margin_inr": 80000,
            "max_loss_inr": None,
            "legs": [{"action": "SELL", "option_type": "CE", "strike": 24000, "lots": 1}],
        }
        res = validate_strategy(
            {
                "strategy": strat,
                "constraints": {"capital_limit": 50000, "risk_preference": "defined_risk"},
            }
        )
        self.assertFalse(res["valid"])
        self.assertGreaterEqual(len(res["violations"]), 2)

    def test_evaluate_strategy_error_handling(self):
        with self.assertRaises(ValueError):
            evaluate_strategy({"symbol": "NIFTY", "spot": -100, "legs": []})
        with self.assertRaises(ValueError):
            evaluate_strategy({"symbol": "NIFTY", "spot": 24000, "legs": []})


if __name__ == "__main__":
    unittest.main()

"""Offline regression checks for the public Orbit model."""
import io
import json
import re
import tempfile
import unittest
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import build

ROUTES = ["2048"] + [f"8192-{start}-{pct}" for start in ("heze", "izar") for pct in (0, 50, 100)]


class CoreTest(unittest.TestCase):
    def test_price_matches_snapshot_minute(self):
        at = datetime(2026, 12, 14, 12, 0, 23, tzinfo=timezone.utc)
        rows = [[1797249660, 1448, 1451, 1449, 1450, 1],
                [1797249600, 1447, 1453, 1452.01, 1449.25, 2]]
        with patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps(rows).encode())):
            quote = build.eth_usd(at)
        self.assertEqual(quote["price"], 1452.01)
        self.assertIn("start=2026-12-14T12:00:00Z&end=2026-12-14T12:01:00Z&granularity=60", quote["url"])

    def test_no_price_for_missing_or_invalid_candle(self):
        at = datetime(2026, 12, 14, 12, 0, 23, tzinfo=timezone.utc)
        for response in (b"[]", b"[[1797249660,1,3,2]]", b"[[1797249600,1,3,-2]]", b"invalid"):
            with patch("urllib.request.urlopen", return_value=io.BytesIO(response)), patch("sys.stderr"):
                self.assertIsNone(build.eth_usd(at))
        with patch("urllib.request.urlopen", side_effect=TimeoutError), patch("sys.stderr"):
            self.assertIsNone(build.eth_usd(at))

    def test_spec_review(self):
        for latest in (b"reviewed", b"changed"):
            with self.subTest(latest=latest), patch("urllib.request.urlopen", side_effect=[
                io.BytesIO(b"reviewed"), io.BytesIO(latest)
            ]) as fetch:
                if latest == b"reviewed":
                    build.check_spec()
                else:
                    with self.assertRaisesRegex(ValueError, "EIP-8558 changed"):
                        build.check_spec()
                self.assertIn(f"/{build.EIP_REVISION}/EIPS/eip-8558.md", fetch.call_args_list[0].args[0])
                self.assertIn("/master/EIPS/eip-8558.md", fetch.call_args_list[1].args[0])

    def test_weekly_freshness_limits(self):
        stamp = datetime(2026, 12, 24, 12, 0, 23, tzinfo=timezone.utc)
        with patch("sys.stderr", new_callable=io.StringIO) as warnings:
            build.check_age(stamp, stamp + timedelta(days=4), 7)
            self.assertEqual(warnings.getvalue(), "")
            build.check_age(stamp, stamp + timedelta(days=7), 7)
            self.assertIn("2026-12-24", warnings.getvalue())
        with self.assertRaisesRegex(ValueError, "over 7 days old"):
            build.check_age(stamp, stamp + timedelta(days=7, seconds=1), 7)
        with self.assertRaisesRegex(ValueError, "future"):
            build.check_age(stamp, stamp - timedelta(seconds=1), 7)

    def test_latest_manifest_prefers_newest_epoch_then_release(self):
        def manifest(epoch, generated):
            return json.dumps(dict(through_epoch=epoch, generated_at=generated)).encode()

        older = manifest(100, "2026-12-24")
        newer = manifest(101, "2026-12-25")
        revised = manifest(101, "2026-12-26")
        for site, repo, expected in ((older, newer, build.UPSTREAM), (newer, older, build.SOURCE),
                                     (newer, revised, build.UPSTREAM), (newer, OSError(), build.SOURCE)):
            with patch.object(build, "download", side_effect=[site, repo]), patch("sys.stderr"):
                self.assertEqual(build.latest_manifest()[0], expected)
        with patch.object(build, "download", side_effect=OSError()), patch("sys.stderr"):
            with self.assertRaisesRegex(ValueError, "No Pintail manifest"):
                build.latest_manifest()

    def test_stale_balances_only_allow_verified_rechecks(self):
        meta = dict(format="stakalytics-treemap-dataset/2", measure="effective_balance_eth",
                    licence="CC-BY-4.0", through_epoch=0, through_time="2020-12-01T12:00:23Z",
                    generated_at="2020-12-02T00:00:00Z",
                    files=[dict(name=name, sha256="expected") for name in ("entities.csv", "validators.csv.gz")])
        published = dict(epoch=0, generated=meta["generated_at"],
                         hashes={row["name"]: row["sha256"] for row in meta["files"]})
        with patch.object(build, "latest_manifest", return_value=(build.SOURCE, meta)), \
                patch.object(build, "download", return_value=b"changed") as fetch:
            for previous in ({}, dict(published, hashes={})):
                with patch.object(build, "page_data", return_value=previous):
                    with self.assertRaisesRegex(ValueError, "2020-12-01.*over 7 days old"):
                        build.release(max_age_days=7)
            with patch.object(build, "page_data", return_value=dict(published, epoch=1)):
                with self.assertRaisesRegex(ValueError, "older than the published page"):
                    build.release(max_age_days=7)
            fetch.assert_not_called()
            with patch.object(build, "page_data", return_value=published), patch("sys.stderr"):
                with self.assertRaisesRegex(ValueError, "Checksum mismatch"):
                    build.release(max_age_days=7)
            fetch.assert_called_once_with(build.SOURCE + "entities.csv")

    def test_offline_date_only_survives_for_same_release(self):
        day = json.loads(max(build.HISTORY.glob("*.json")).read_text())
        previous = dict(day, checked="2026-12-31")
        for prior, expected in ((previous, "2026-12-31"), (dict(previous, hashes={}), None), ({}, None)):
            with patch.object(build, "page_data", return_value=prior), patch.object(build, "save") as save:
                build.build()
                rendered = json.loads(re.search(r'id="data">(.*?)</script>', save.call_args.args[1])[1])
                self.assertEqual(rendered.get("checked"), expected)
                self.assertEqual(rendered["date"], day["date"])

    def test_update_date_ignores_routine_checks(self):
        def render(previous, checked):
            with patch.object(build, "page_data", return_value=previous), patch.object(build, "save") as save:
                build.build(checked=checked)
                return json.loads(re.search(r'id="data">(.*?)</script>', save.call_args.args[1])[1])

        first = render({}, "2026-12-31")
        repeat = render(first, "2027-01-02")
        self.assertEqual(repeat["updated"], "2026-12-31")
        self.assertEqual(repeat["checked"], "2027-01-02")
        for changed in (dict(repeat, coreSize=7168), dict(repeat, hashes={})):
            self.assertEqual(render(changed, "2027-01-03")["updated"], "2027-01-03")

    def test_equal_boundary_probabilities(self):
        # One seat left for three equal candidates. Lower balances get no weight.
        rows = Counter({(100, "a", "x"): 1, (60, "b", "x"): 2,
                        (60, "", "y"): 1, (32, "z", "x"): 1})
        network = [Counter(a=100, b=120, z=32) + Counter({"": 60}), Counter(x=252, y=60)]
        m = build.select(rows, network, {}, size=2)
        self.assertEqual((m["cutoff"], m["drawn"], m["tied"], m["eth"]), (60, 1, 3, 160))
        self.assertEqual([(r["id"], r["weight"], r["seats"]) for r in m["operator"]],
                         [("a", 300, 3), ("b", 120, 2), ("", 60, 1)])
        self.assertEqual([r["weight"] for r in m["allocator"]], [420, 60])

    def test_packing_respects_all_three_boundaries(self):
        pools = {("a", "x", "y"): ([32, 32, 32], [2000]),
                 ("a", "x", "z"): ([32], []),
                 ("a", "w", "y"): ([32], []),
                 ("b", "x", "y"): ([32], [])}
        fixed = Counter({(32, "", "y"): 2})
        state, moved = build.ordinary_2048(pools, 192)
        self.assertEqual(build.buckets_for(fixed, state), Counter({
            (2032, "x", "y"): 1, (64, "x", "y"): 1, (32, "x", "z"): 1,
            (32, "w", "y"): 1, (32, "x", "y"): 1, (32, "", "y"): 2}))
        self.assertEqual(moved, 64)
        self.assertEqual(fixed, Counter({(32, "", "y"): 2}))
        for kwargs in (dict(budget_eth=1000), dict(batch_pct=100)):
            final, _ = build.combine(pools, **kwargs)
            for key, (legacy, compound) in pools.items():
                self.assertEqual(sum(legacy)+sum(compound), sum(map(sum, final[key])))

    def test_budget_is_proportional_and_label_independent(self):
        pools = {("a", "x", "alpha"): ([32] * 4, [2048, 1024]),
                 ("b", "y", "beta"): ([32] * 2, [])}
        packed, moved = build.ordinary_2048(pools, 96)
        self.assertEqual(moved, 96)
        self.assertEqual(build.buckets_for(Counter(), packed), Counter({
            (2048, "x", "alpha"): 1, (1088, "x", "alpha"): 1,
            (32, "x", "alpha"): 2, (64, "y", "beta"): 1}))
        self.assertEqual(build.ordinary_2048(pools, 0)[1], 0)
        self.assertEqual(build.ordinary_2048(pools, 47)[1], 0)

    def test_four_full_validators_use_three_source_balances(self):
        key = ("a", "x", "alpha")
        pools = {key: ([], [2048] * 4)}
        for budget in (0, 2047, 2048, 6143, 6144, 8192):
            out, info = build.combine(pools, budget_eth=budget)
            n = min(3, budget // 2048)
            self.assertEqual(info["eth"], 2048*n)
            self.assertEqual(info["fullSources"], n)
            self.assertEqual(sorted(out[key][1]), [2048]*(3-n) + [2048*(1+n)])
        for pct, n in ((0, 0), (50, 1), (100, 3)):
            out, info = build.combine(pools, batch_pct=pct)
            self.assertEqual((info["sources"], info["eth"]), (n, n*2048))
            self.assertEqual(info["potential"], 6144)
        self.assertEqual(out[key], ([], [8192]))
        self.assertEqual(pools[key], ([], [2048]*4))

    def test_batch_has_no_new_targets_or_chains(self):
        key = ("a", "x", "alpha")
        pools = {key: ([32] * 4, [])}
        out, info = build.combine(pools, batch_pct=100)
        self.assertEqual(out, pools)
        self.assertEqual(info["potential"], 0)
        out, info = build.combine({key: ([32, 32], [8192, 8180, 2048, 2048])}, batch_pct=100)
        self.assertEqual(sorted(out[key][1]), [4160, 8180, 8192])
        self.assertEqual(info["eth"], 2112)
        with self.assertRaises(ValueError):
            build.combine(pools, batch_pct=100, budget_eth=1)

    def test_days_after_heze_only(self):
        # One labelled pool plus a fixed set large enough to select a core.
        key = ("a", "x", "alpha")
        pools = {key: ([], [2048]*4)}
        fixed = Counter({(32, "x", "alpha"): build.SEATS})
        total = 32 * build.SEATS + 8192
        network = [Counter(x=total), Counter(alpha=total)]
        for day in (1, 5, 6):
            states = dict(build.project(fixed, pools, network, {}, build.date(2027, 3, day),
                                        build.date(2027, 3, 5), build.date(2027, 3, 7), 2048,
                                        build.date(2027, 1, 26), 2048))
            early = states["8192-heze-0"]
            self.assertEqual(early["after"]["eth"], (7-max(day, 5))*2048)
            self.assertEqual(states["8192-izar-0"]["moved"], 0)
            self.assertEqual(states["8192-izar-100"]["batch"]["eth"], 6144)
            self.assertEqual(states["8192-heze-100"]["validators"], build.SEATS+1)

    def test_mainnet_counts_allocators_outside_the_core(self):
        # The largest allocator can own many smaller validators with no core seat.
        header = "validator_index effective_balance_eth credentials_prefix withdrawal_address operator_organisation organisation operator_basis allocator_basis".split()
        rows = [header]
        # Keep network stake independent of core size for the churn calculation.
        pool_size = 7200
        for label, amount, count in (("large", 2048, pool_size), ("small", 1024, 3*pool_size), ("", 1024, pool_size)):
            for _ in range(count):
                rows.append([len(rows), amount, "0x00", "", "operator", label, "", "inferred"])
        day = build.aggregate(iter(rows), {}, len(rows)-1, build.date(2027, 9, 1))
        self.assertEqual([r["id"] for r in day["models"]["snapshot"]["allocator"]], ["large"])
        self.assertEqual([r["id"] for r in day["mainnet"]], ["small","large"])
        self.assertEqual(day["mainnet"][0]["inferred"], 3072*pool_size)
        self.assertEqual(day["active"], 6144*pool_size)

    def test_network_benchmarks(self):
        day = json.loads(max(build.HISTORY.glob("*.json")).read_text())
        horizons, rates, window = build.rates(day["active"])
        start = build.date.fromisoformat(day["date"])
        fork = build.date.fromisoformat(window["glamsterdam"])
        heze = build.date.fromisoformat(window["heze"])
        self.assertEqual(set(rates), set(build.CASES))
        self.assertEqual(rates["base"], round(window["sources"] * window["sourceETH"] / window["days"]))
        self.assertLess(rates["base"], rates["optimistic"])
        self.assertNotIn("targets", day)
        self.assertNotIn("legacy", day)
        for end in horizons:
            days = (build.date.fromisoformat(end) - build.date.fromisoformat(day["date"])).days
            for case, rate in rates.items():
                after_rate = rate if case == "base" else window["postGloas"]
                finish = build.date.fromisoformat(end)
                split = max(start, heze)
                for route in ROUTES:
                    key = f"{route}-{case}-{end}"
                    if days <= 0:
                        self.assertNotIn(key, day["models"])
                        continue
                    m = day["models"][key]
                    self.assertLessEqual(m["moved"], build.consolidation_budget(start, finish, fork, rate, after_rate))
                    self.assertGreaterEqual(m["moved"], 0)
                    if route == "2048":
                        continue
                    _, cap_start, pct = route.split("-")
                    after = m["after"]
                    batch = m["batch"]
                    self.assertEqual(m["moved"], m["before"] + after["eth"])
                    self.assertLessEqual(batch["eth"]*100, int(pct)*batch["potential"])
                    baseline = day["models"][f"8192-{cap_start}-0-{case}-{end}"]
                    self.assertEqual(m["validators"] + batch["sources"], baseline["validators"])
                    if pct == "100":
                        self.assertEqual(batch["eth"], batch["potential"])
                    if cap_start == "izar":
                        self.assertEqual(after["eth"], 0)
                        if pct == "0":
                            self.assertEqual(m["allocator"], day["models"][f"2048-{case}-{end}"]["allocator"])
                    else:
                        self.assertLessEqual(m["before"], build.consolidation_budget(start, split, fork, rate, after_rate))
                        self.assertLessEqual(after["eth"], build.consolidation_budget(split, finish, fork, rate, after_rate))

    def test_glamsterdam_churn(self):
        _, rates, window = build.rates(44_292_283)
        self.assertEqual(rates, {"base": 67055, "optimistic": 94275})
        self.assertEqual(window["postGloas"], 151875)
        for start, end, expected in ((24, 26, 2*94275), (25, 27, 94275+151875),
                                     (26, 28, 2*151875), (27, 27, 0), (27, 29, 2*151875)):
            self.assertEqual(build.consolidation_budget(
                build.date(2027, 1, start), build.date(2027, 1, end),
                build.date(2027, 1, 26), 94275, 151875), expected)
        self.assertEqual(build.rates(44_292_283+65536)[2]["postGloas"], 151875+225)

    def test_probability_without_replacement(self):
        self.assertAlmostEqual(build.draw_probability(4, 2, 2, 2), 1/6)
        self.assertAlmostEqual(build.draw_probability(4, 2, 2, 1), 5/6)
        self.assertEqual(build.draw_probability(4, 2, 3, 1), 1)
        self.assertEqual(build.draw_probability(4, 2, 3, 3), 0)
        model = dict(tied=9000, drawn=build.SEATS, allocator=[
            dict(id=str(i), seats=n*build.SEATS) for i, n in enumerate((3000, 1500, 1500, 1500, 1500))])
        odds = build.close_draws(model)
        self.assertEqual([odds[k]["required"] for k in ("third", "half", "twoThirds")],
                         [1707, 2561, 3414])
        self.assertEqual(build.close_draws(dict(model, drawn=build.SEATS-1)), {})
        self.assertEqual(build.close_draws(dict(model, tied=build.SEATS)), {})

    def test_single_fork_timeline(self):
        day = json.loads((build.HISTORY / "2026-12-24.json").read_text())
        models = day["models"]
        self.assertEqual(day["window"]["heze"], "2027-02-01")
        self.assertEqual(day["horizons"], ["2027-02-15"])
        self.assertEqual(len(models), 15)
        self.assertEqual(models["snapshot"]["eth"], 10_349_182)
        self.assertEqual(models["snapshot"]["cutoff"], 1938)
        base = models["2048-base-2027-02-15"]
        optimistic = models["2048-optimistic-2027-02-15"]
        self.assertEqual((base["eth"], base["cutoff"]), (10_464_313, 2019))
        self.assertEqual((optimistic["eth"], optimistic["cutoff"]), (10_485_705, 2046))
        self.assertEqual(build.close_draws(base), {})
        self.assertEqual(models["8192-heze-0-optimistic-2027-02-15"]["eth"], 12_084_842)
        weights = [r["weight"] for r in base["allocator"] if r["id"]]
        self.assertLess(weights[0]*3, base["eth"]*base["tied"]*2)
        self.assertGreaterEqual(sum(weights[:2])*3, base["eth"]*base["tied"]*2)

    def test_majority_draw_when_all_seats_are_tied(self):
        model = dict(tied=9929, drawn=build.SEATS, allocator=[
            dict(id=str(i), seats=n*build.SEATS) for i, n in enumerate((3000, 2023, 2000, 1906))])
        odds = build.close_draws(model)["half"]
        self.assertEqual((odds["groups"], odds["candidates"], odds["required"]), (2, 5023, 2561))
        self.assertAlmostEqual(odds["chance"], 0.8832821002730, places=9)

    def test_reject_incomplete_download(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            manifest = dict(format="stakalytics-treemap-dataset/2",
                            measure="effective_balance_eth", licence="CC-BY-4.0",
                            through_epoch=0, through_time="2020-12-01T12:00:23Z",
                            generated_at="2020-12-02T00:00:00Z",
                            files=[dict(name="entities.csv", sha256="wrong"),
                                   dict(name="validators.csv.gz", sha256="wrong")])
            (path / "manifest.json").write_text(json.dumps(manifest))
            (path / "entities.csv").write_text("")
            with self.assertRaisesRegex(ValueError, "Checksum"):
                build.release(path)

    def test_history(self):
        for path in build.HISTORY.glob("*.json"):
            day = json.loads(path.read_text())
            self.assertEqual(day["date"], path.stem)
            self.assertFalse(re.search(r'0x[0-9a-f]{40}', path.read_text(), re.I))
            for scenario, m in day["models"].items():
                for role in build.ROLES:
                    groups = m[role]
                    self.assertEqual(sum(r["seats"] for r in groups), day.get("coreSize", 6144) * m["tied"])
                    self.assertEqual(sum(r["weight"] for r in groups), m["eth"] * m["tied"])
                    for row in groups:
                        self.assertLessEqual(row["weight"], row["network"] * m["tied"])
                        if scenario == "snapshot":
                            self.assertLessEqual(row["inferred"], row["weight"])

    def test_reject_old_core(self):
        day = json.loads(max(build.HISTORY.glob("*.json")).read_text())
        for old_size in (7168, None):
            day["coreSize"] = old_size
            with self.subTest(size=old_size), patch.object(build, "save") as save:
                with self.assertRaisesRegex(ValueError, "Core size changed"):
                    build.build(day)
                save.assert_not_called()

    def test_offline_page_and_stale_release(self):
        with patch.object(build, "save") as save:
            build.build()
            self.assertEqual(save.call_args.args[1], (build.ROOT / "index.html").read_text())
            embedded = re.search(r'id="data">(.*?)</script>', save.call_args.args[1])
            day = json.loads(embedded[1])
            self.assertEqual(day["date"], max(p.stem for p in build.HISTORY.glob("*.json")))
            expected = {"snapshot"}
            for end in day["horizons"]:
                self.assertGreater(end, day["date"])
                expected.update(f"{cap}-{case}-{end}" for cap in ROUTES for case in build.CASES)
            self.assertNotRegex(save.call_args.args[1], r"[\u2018\u2019]|&[lr]squo;")
            self.assertNotIn("Export CSV", save.call_args.args[1])
            self.assertIn(f"/blob/{build.EIP_REVISION}/EIPS/eip-8558.md", save.call_args.args[1])
            self.assertNotIn("__EIP_REVISION__", save.call_args.args[1])
            self.assertEqual((day["coreSize"], day["orbitSize"]), (5120, 1024))
            self.assertIn("/blob/v1.7.5/configs/mainnet.yaml#L162-L164", save.call_args.args[1])
            self.assertIn("5,120 core validators", save.call_args.args[1])
            self.assertIn("1,024 validators outside the core", save.call_args.args[1])
            self.assertIn("10.49M ETH", save.call_args.args[1])
            self.assertEqual(set(day["models"]), expected)
            for key, model in day["models"].items():
                self.assertNotIn("operator", model)
                cap = 2048 if key == "snapshot" else int(key.split("-")[0])
                self.assertLessEqual(model["eth"], min(build.SEATS * cap, day["active"]))
                self.assertLessEqual(model["validators"], day["validators"])
                self.assertGreaterEqual(model["validators"], build.SEATS)
            save.reset_mock()
            with self.assertRaisesRegex(ValueError, "older"):
                build.build({"epoch": 0, "generated": "2020-12-01"})
            save.assert_not_called()

    def test_projection_expiry(self):
        day = json.loads(max(build.HISTORY.glob("*.json")).read_text())
        for i, end in enumerate(day["horizons"]):
            day["date"] = end
            with patch.object(build, "save") as save:
                build.build(day)
                embedded = re.search(r'id="data">(.*?)</script>', save.call_args.args[1])
                public = json.loads(embedded[1])
                remaining = day["horizons"][i+1:]
                self.assertEqual(public["horizons"], remaining)
                self.assertEqual(set(public["models"]), {"snapshot"} | {
                    f"{cap}-{case}-{h}" for cap in ROUTES for case in build.CASES for h in remaining})


if __name__ == "__main__":
    unittest.main()

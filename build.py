"""Generate the standalone Orbit dashboard from Stakalytics public releases."""
import argparse
import base64
import csv
import gzip
import hashlib
import io
import json
import math
import sys
import urllib.request
from collections import Counter, defaultdict, deque
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HISTORY = ROOT / "history"
SOURCE = "https://pintail.xyz/staking/treemap/data/dataset/"
UPSTREAM = "https://raw.githubusercontent.com/pintail-xyz/staking/main/treemap/data/dataset/"
EIP_REVISION = "29924da5c9bda1e8d953e63407aa260d551a6892"
SEATS = 5120
ORBIT_SEATS = 1024
MIGRATIONS = ("stress", "base", "optimistic")
BATCHES = (0, 50, 100)
CASES = ("none", "base", "optimistic")
ROLES = ("operator", "allocator")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def check_spec():
    def draft(revision):
        url = f"https://raw.githubusercontent.com/ethereum/EIPs/{revision}/EIPS/eip-8558.md"
        with urllib.request.urlopen(url, timeout=30) as response:
            return response.read()

    reviewed = draft(EIP_REVISION)
    require(reviewed and reviewed == draft("master"),
            "EIP-8558 changed. Review https://github.com/ethereum/EIPs/commits/master/EIPS/eip-8558.md "
            "and check the model before updating EIP_REVISION.")


def eth_usd(at):
    """Use the first Coinbase trade in the UTC minute containing the snapshot."""
    minute = at.replace(second=0, microsecond=0)
    start = minute.strftime("%Y-%m-%dT%H:%M:%SZ")
    end = (minute + timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    url = f"https://api.exchange.coinbase.com/products/ETH-USD/candles?start={start}&end={end}&granularity=60"
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "pq-orbit-diversity-sim/1.0 (+https://github.com/ladidan/pq-orbit-diversity-sim)"})
        with urllib.request.urlopen(request, timeout=12) as response:
            candles = json.load(response)
        for row in candles:
            timestamp, low, high, price = row[:4]
            if (timestamp == minute.timestamp() and type(price) in (float, int)
                    and math.isfinite(price) and 0 < low <= price <= high):
                return {"price": price, "url": url}
    except (OSError, ValueError, TypeError, KeyError):
        pass
    print("No new Coinbase ETH/USD price for the snapshot minute.", file=sys.stderr)
    return None


def check_age(stamp, now, max_age_days):
    age = now - stamp
    require(age >= timedelta(0), f"Stakalytics balance timestamp {stamp.isoformat()} is in the future")
    require(age <= timedelta(days=max_age_days),
            f"Stakalytics balances from {stamp.date()} are over {max_age_days} days old. "
            "Retry when a newer release is available.")
    if age > timedelta(days=4):
        print(f"Warning: Stakalytics balances from {stamp.date()} are over four days old.",
              file=sys.stderr)


def download(url):
    request = urllib.request.Request(url, headers={"Cache-Control": "no-cache"})
    with urllib.request.urlopen(request, timeout=90) as response:
        return response.read()


def latest_manifest():
    # GitHub Pages can lag behind Pintail's dataset repository.
    releases = []
    for source in (SOURCE, UPSTREAM):
        try:
            meta = json.loads(download(source + "manifest.json"))
            releases.append((source, meta))
        except (OSError, ValueError) as error:
            print(f"Could not check {source} ({error})", file=sys.stderr)
    require(releases, "No Pintail manifest available")
    return max(releases, key=lambda r: (int(r[1]["through_epoch"]), r[1]["generated_at"]))


def page_data(path):
    if not path.exists():
        return {}
    data = path.read_text(encoding="utf-8").partition('id="data">')[2].partition('</script>')[0]
    return json.loads(data)


def same_release(a, b):
    return all(a.get(k) == b[k] for k in ("epoch", "generated", "hashes"))


def release(folder=None, max_age_days=None):
    if folder:
        meta = json.loads((folder / "manifest.json").read_bytes())
    else:
        source, meta = latest_manifest()

    require(meta["format"] == "stakalytics-treemap-dataset/2"
            and meta["measure"] == "effective_balance_eth"
            and meta["licence"] == "CC-BY-4.0", "Review changed data format or licence")
    epoch = int(meta["through_epoch"])
    at = datetime.fromtimestamp(1606824023 + 384 * epoch, timezone.utc)
    require(at.strftime("%Y-%m-%dT%H:%M:%SZ") == meta["through_time"], "Invalid epoch")
    files = {f["name"]: f for f in meta["files"]}
    hashes = {k: files[k]["sha256"] for k in ("validators.csv.gz", "entities.csv")}
    identity = dict(epoch=epoch, generated=meta["generated_at"], hashes=hashes)
    if not folder:
        published = page_data(ROOT / "docs" / "index.html")
        require(epoch >= published.get("epoch", 0) and identity["generated"] >= published.get("generated", ""),
                "Pintail release is older than the published page")
    if max_age_days is not None:
        now = datetime.now(timezone.utc)
        if not folder and same_release(published, identity) and now - at > timedelta(days=max_age_days):
            print(f"Pintail still lists the published {at.date()} balances. Rechecking files.", file=sys.stderr)
        else:
            check_age(at, now, max_age_days)

    def verified(name):
        data = (folder / name).read_bytes() if folder else download(source + name)
        digest = hashlib.sha256(data).hexdigest()
        require(digest == hashes[name], f"Checksum mismatch for {name}")
        return data

    entities = verified("entities.csv")
    names = {r["entity"]: r["name"] for r in csv.DictReader(io.StringIO(entities.decode()))}
    require(len(names) == files["entities.csv"]["rows"], "Entity count mismatch")
    validators = verified("validators.csv.gz")
    with gzip.open(io.BytesIO(validators), "rt", encoding="utf-8", newline="") as stream:
        result = aggregate(csv.reader(stream), names, files["validators.csv.gz"]["rows"], at.date())
    result.update(epoch=epoch, date=at.date().isoformat(), time=meta["through_time"],
                  generated=meta["generated_at"], commit=meta["provenance"]["commit"], hashes=hashes)
    if not folder:
        result["ethUsd"] = eth_usd(at)
    return result


def rates(active_eth):
    """Compare historical demand with the churn limits at snapshot stake."""
    with (ROOT / "projections.csv").open() as f:
        row, = csv.DictReader(f)
    start, end = (date.fromisoformat(row[k]) for k in ("window_start", "window_end"))
    days = (end - start).days + 1
    izar = date.fromisoformat(row["assumed_izar"])
    heze = date.fromisoformat(row["assumed_heze"])
    glamsterdam = date.fromisoformat(row["assumed_glamsterdam"])
    require(days > 0 and end < glamsterdam < heze < izar, "Invalid projection dates")
    base = round(int(row["merge_sources"]) * int(row["eth_per_source"]) / days)
    # Before Gloas, activation/exit churn is subtracted. EIP-8061 separates the budgets.
    epoch_limit = active_eth // 65536
    optimistic = max(0, epoch_limit - 256) * 225
    require(0 < base < optimistic, "Review consolidation benchmarks")
    return [izar.isoformat()], dict(none=0, base=base, optimistic=optimistic), dict(
        start=start.isoformat(), end=end.isoformat(), days=days, sources=int(row["merge_sources"]),
        sourceETH=int(row["eth_per_source"]), heze=heze.isoformat(),
        glamsterdam=glamsterdam.isoformat(), postGloas=epoch_limit * 225)


def buckets_for(fixed, pools):
    buckets = fixed.copy()
    for (_, operator, allocator), (legacy, compound) in pools.items():
        for value, n in (Counter(legacy) + Counter(compound)).items():
            buckets[value, operator, allocator] += n
    return buckets


def ordinary_2048(pools, budget_eth):
    """Keep the original 0x01 source model until the higher cap takes effect."""
    total = sum(sum(sources) for sources, _ in pools.values())
    result = {}
    moved = 0
    for key, (sources, targets) in pools.items():
        budget = sum(sources) * min(total, budget_eth) // max(total, 1)
        dest = sorted(targets)
        full = []
        todo = deque(sorted(sources))
        while todo and todo[0] <= budget:
            src = todo[0]
            while dest and dest[-1] + src > 2048:
                full.append(dest.pop())
            if not dest:
                if len(todo) < 2:
                    break
                dest.append(todo.pop())
                continue
            todo.popleft()
            dest[-1] += src
            moved += src
            budget -= src
        result[key] = (list(todo), full + dest)
    return result, moved


def participation_hash():
    return hashlib.sha256((ROOT / "participation.csv").read_bytes()).hexdigest()


def participation():
    """Illustrative shares of stake by allocator, in five-point steps."""
    plans = {}
    with (ROOT / "participation.csv").open() as stream:
        for row in csv.DictReader(stream):
            label = row["allocator"]
            rates = [int(row[case]) for case in MIGRATIONS]
            require(label and label not in plans and row["selection"] in ("spread", "largest")
                    and rates == sorted(rates) and all(v in range(0, 101, 5) for v in rates),
                    f"Invalid participation assumptions for {label}")
            plans[label] = (dict(zip(MIGRATIONS, rates)), row["selection"])
    require("*" in plans, "Missing default participation assumptions")
    return plans


def migrate(fixed, pools, case, plans):
    """Select whole validators after ordinary consolidations, before the Izar batch.

    Work from largest to smallest within each allocator. Select validators in a
    repeatable 20-validator cycle, or fill the stake allowance largest first.
    Keep the order identical across cases so higher rates retain earlier picks.
    """
    require(case in MIGRATIONS, "Invalid migration scenario")
    groups = defaultdict(list)
    for key, balances in pools.items():
        for kind, values in enumerate(balances):
            for eth, n in Counter(values).items():
                groups[key[2]].append((eth, kind, key, n))
    for key, n in fixed.items():
        groups[key[2]].append((key[0], -1, key, n))

    other = Counter()
    retained = defaultdict(lambda: ([], []))
    for allocator, entries in groups.items():
        rates, selection = plans.get(allocator, plans["*"])
        pct = rates[case]
        remaining = sum(eth * n for eth, _, _, n in entries) * pct // 100
        # A stride coprime to 20 spreads each five-point increment across balances.
        offset = hashlib.sha256(allocator.encode()).digest()[0] % 20
        ranks = [(offset + i * 7) % 20 for i in range(20)]
        position = 0
        for eth, kind, key, n in sorted(entries, reverse=True):
            if selection == "largest":
                count = min(n, remaining // eth) if eth else 0
                # Stop at the first balance that exceeds the allowance.
                remaining = remaining - count * eth if count == n else 0
            else:
                full, extra = divmod(n, 20)
                count = full * (pct // 5) + sum(
                    ranks[(position + i) % 20] < pct // 5 for i in range(extra))
                position += n
            if count:
                if kind == -1:
                    other[key] = count
                else:
                    retained[key][kind].extend([eth] * count)
    return other, dict(retained)


def combine(pools, *, batch_pct):
    """Model whole transfers at Izar into self-registered 0x01 or 0x02 targets."""
    require(batch_pct in BATCHES, "Invalid fork participation")
    result = {}
    moved = sources = potential = 0
    for key, balances in pools.items():
        # Both credential types can opt into 8,192 ETH at registration.
        # Preserve the original type for accounting. Each validator is used once.
        candidates = deque(sorted((eth, kind) for kind, values in enumerate(balances)
                                  for eth in values))
        plan = []
        while candidates:
            target, target_kind = candidates.pop()
            room = 8192 - target
            incoming = []
            while candidates and candidates[0][0] <= room:
                src, kind = candidates.pop() if candidates[-1][0] <= room else candidates.popleft()
                incoming.append((src, kind))
                room -= src
            plan.append((target, target_kind, incoming))
        amount = sum(src for _, _, incoming in plan for src, _ in incoming)
        potential += amount
        budget = amount * batch_pct // 100
        remaining = [], []
        for target, target_kind, incoming in plan:
            for src, kind in incoming:
                if src > budget:
                    remaining[kind].append(src)
                    continue
                target += src
                budget -= src
                moved += src
                sources += 1
            require(target <= 8192, "Overfilled target")
            remaining[target_kind].append(target)
        result[key] = remaining
    return result, dict(eth=moved, sources=sources, potential=potential)


def consolidation_budget(start, end, glamsterdam, before_rate, after_rate):
    """Ordinary churn for [start, end), using whole days as for Heze and Izar."""
    split = min(end, max(start, glamsterdam))
    return (split - start).days * before_rate + (end - split).days * after_rate


def project(fixed, pools, network, names, budget):
    """Apply the pre-fork queue, then migration and the Izar batch."""
    state, moved = ordinary_2048(pools, budget)
    plans = participation()
    for migration in MIGRATIONS:
        other, participating = migrate(fixed, state, migration, plans)
        active = sum(k[0] * n for k, n in other.items()) + sum(
            sum(a) + sum(b) for a, b in participating.values())
        for batch_pct in BATCHES:
            final, batch = combine(participating, batch_pct=batch_pct)
            buckets = buckets_for(other, final)
            core = select(buckets, network, names, migrated=active)
            yield f"{migration}-{batch_pct}", dict(core, active=active, validators=sum(buckets.values()),
                                            moved=moved, batch=batch)


def select(buckets, network, names, size=SEATS, *, migrated=None):
    # All rows at the boundary have equal selection probability. Use integer
    # numerators with one common divisor to avoid rounding before thresholds.
    distribution = Counter()
    for (balance, op, alloc), count in buckets.items():
        distribution[balance] += count
    active = sum(balance * n for balance, n in distribution.items())
    # Network weights always describe pre-fork mainnet for the comparison chart.
    if migrated is None:
        require(all(sum(c.values()) == active for c in network), "Stake changed")
    else:
        require(active == migrated <= sum(network[1].values()), "Migrated stake changed")
    left = size
    for cutoff, tied in sorted(distribution.items(), reverse=True):
        if left <= tied:
            break
        left -= tied
    else:
        raise ValueError("Too few candidates")
    require(cutoff >= 32, "Check low-balance eligibility")
    stake, seats = [Counter(), Counter()], [Counter(), Counter()]
    for (balance, op, allocator), count in buckets.items():
        if balance < cutoff:
            continue
        numerator = count * (left if balance == cutoff else tied)
        for i, key in enumerate((op, allocator)):
            seats[i][key] += numerator
            stake[i][key] += numerator * balance

    total = sum(stake[0].values())
    require(total % tied == 0, "Invalid core stake")
    result = dict(eth=total // tied, cutoff=cutoff, tied=tied, drawn=left)
    for i, role in enumerate(ROLES):
        require(sum(seats[i].values()) == size * tied and sum(stake[i].values()) == total,
                "Invalid core totals")
        require(any(stake[i]), f"No named {role}s")
        result[role] = [
            dict(id=k, name=names.get(k, k) if k else "Unattributed",
                 weight=stake[i][k], seats=seats[i][k], network=network[i][k])
            for k in sorted(stake[i], key=lambda k: (-stake[i][k], k))
        ]
    return result


def aggregate(rows, names, expected, as_of):
    header = next(rows)
    idx, eb, prefix, addr, op, alloc = map(header.index, (
        "validator_index", "effective_balance_eth", "credentials_prefix",
        "withdrawal_address", "operator_organisation", "organisation"))
    basis = (header.index("operator_basis"), header.index("allocator_basis"))
    inferred = [Counter(), Counter()]
    original, fixed, pools = Counter(), Counter(), defaultdict(lambda: ([], []))
    network = [Counter(), Counter()]
    seen = set()
    for row in rows:
        index, eth = int(row[idx]), int(row[eb])
        require(index >= 0 and index not in seen and 0 <= eth <= 2048, "Unexpected validator")
        seen.add(index)
        operator, allocator = row[op], row[alloc]
        network[0][operator] += eth
        network[1][allocator] += eth
        original[eth, operator, allocator] += 1
        for i, key in enumerate((operator, allocator)):
            if key and row[basis[i]] == "inferred":
                inferred[i][eth, key] += 1
        if (eth > 0 and row[prefix] in ("0x01", "0x02") and len(row[addr]) == 42
                and row[addr] != "0x" + "0" * 40 and operator and allocator):
            pools[row[addr], operator, allocator][int(row[prefix] == "0x02")].append(eth)
        else:
            fixed[eth, operator, allocator] += 1
    require(len(seen) == expected, "Wrong number of validators")
    base = select(original, network, names)
    for i, role in enumerate(ROLES):
        weights = Counter()
        for (eth, key), n in inferred[i].items():
            if eth >= base["cutoff"]:
                weights[key] += eth * n * (base["drawn"] if eth == base["cutoff"] else base["tied"])
        for row in base[role]:
            row["inferred"] = weights[row["id"]]
    active = sum(network[0].values())
    models = {"snapshot": dict(base, moved=0, validators=expected, active=active)}
    horizons, cases, window = rates(active)
    glamsterdam = date.fromisoformat(window["glamsterdam"])
    for horizon in horizons:
        end = date.fromisoformat(horizon)
        if end <= as_of:
            continue
        for case, pace in cases.items():
            after_rate = window["postGloas"] if case == "optimistic" else pace
            budget = consolidation_budget(as_of, end, glamsterdam, pace, after_rate)
            for route, model in project(fixed, pools, network, names, budget):
                models[f"{route}-{case}-{horizon}"] = model
    # Rank the full validator set independently of who qualifies for the core.
    mainnet = []
    cumulative = 0
    for key, weight in network[1].most_common():
        if not key:
            continue
        estimate = sum(eth * n for (eth, label), n in inferred[1].items() if label == key)
        mainnet.append(dict(id=key, name=names.get(key, key), weight=weight, inferred=estimate))
        cumulative += weight
        if cumulative * 3 >= active * 2:
            break
    return dict(validators=expected, active=active, coreSize=SEATS, models=models, mainnet=mainnet,
                participationHash=participation_hash(),
                horizons=horizons, rates=cases, window=window)


def draw_probability(population, candidates, seats, required):
    """Hypergeometric upper tail for a fixed group, sampled without replacement."""
    if required <= max(0, seats - (population - candidates)):
        return 1.0
    if required > min(candidates, seats):
        return 0.0

    def log_choose(n, k):
        return math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)

    normalizer = log_choose(population, seats)
    return min(1.0, math.fsum(
        math.exp(log_choose(candidates, k) + log_choose(population - candidates, seats - k) - normalizer)
        for k in range(required, min(candidates, seats) + 1)
    ))


def close_draws(model):
    """Show a probability near a threshold only when all seats are tied."""
    tied, drawn = model["tied"], model["drawn"]
    if drawn != SEATS or tied <= drawn:
        return {}
    # Seats store expected counts multiplied by tied. Each tied key contributes drawn.
    totals = []
    count = 0
    for row in model["allocator"]:
        if row["id"]:
            count += row["seats"] // drawn
            totals.append(count)
    odds = {}
    for key, num, den, inclusive in (("third", 1, 3, False), ("half", 1, 2, False),
                                     ("twoThirds", 2, 3, True)):
        groups, candidates = min(enumerate(totals, 1), key=lambda x: abs(x[1]*den - tied*num))
        if abs(candidates*den - tied*num)*100 >= tied*den:
            continue
        required = (drawn*num + den - 1)//den if inclusive else drawn*num//den + 1
        chance = draw_probability(tied, candidates, drawn, required)
        if 0 < chance < 1:
            odds[key] = dict(groups=groups, candidates=candidates, required=required, chance=chance)
    return odds


def save(path, text):
    temp = path.with_suffix(".tmp")
    temp.write_text(text, encoding="utf-8")
    temp.replace(path)


def build(snapshot=None, checked=None):
    HISTORY.mkdir(exist_ok=True)
    paths = sorted(HISTORY.glob("????-??-??.json"))
    latest = json.loads(paths[-1].read_text()) if paths else None
    if snapshot and latest:
        require(snapshot["epoch"] >= latest["epoch"] and
                snapshot["generated"] >= latest["generated"], "Source older than latest saved snapshot")
        if snapshot["epoch"] == latest["epoch"] and not snapshot.get("ethUsd") and latest.get("ethUsd"):
            snapshot["ethUsd"] = latest["ethUsd"]
    day = snapshot or latest
    require(day and "horizons" in day, "Refresh from a public release first")
    require("mainnet" in day, "Refresh from a public release to include mainnet allocator totals")
    require((day["horizons"], day.get("rates"), day.get("window")) == rates(day["active"]), "Rebuild after updating projections")
    horizons = [h for h in day["horizons"] if h > day["date"]]
    routes = [f"{migration}-{batch}" for migration in MIGRATIONS for batch in BATCHES]
    # Keep alternative paces in the saved aggregates for sensitivity checks only.
    keys = ["snapshot"] + [f"{route}-base-{h}" for h in horizons for route in routes]
    require(day.get("coreSize") == SEATS, "Core size changed. Rebuild from a public release first")
    require(day.get("participationHash") == participation_hash(), "Rebuild after updating participation rates")
    public = {**day, "orbitSize": ORBIT_SEATS, "horizons": horizons, "models": {
        key: {k: v for k, v in day["models"][key].items() if k != "operator"} for key in keys}}
    for model in public["models"].values():
        model["drawOdds"] = close_draws(model)
    # A repeat check of the same data and simulation only changes the tooltip.
    updated = None
    for path in (ROOT / "index.html", ROOT / "docs" / "index.html"):
        previous = page_data(path)
        if not same_release(previous, day):
            continue
        checked = checked or previous.get("checked")
        results = {k: v for k, v in previous.items() if k not in ("updated", "checked")}
        if results == public:
            updated = previous.get("updated") or previous.get("checked")
            break
    if checked:
        public["checked"] = checked
        public["updated"] = updated or checked
    payload = json.dumps(public, separators=(",", ":")).replace("<", r"\u003c")
    html = (ROOT / "template.html").read_text()
    html = html.replace("__EIP_REVISION__", EIP_REVISION)
    html = html.replace("__CORE_SEATS__", f"{SEATS:,}").replace("__ORBIT_SEATS__", f"{ORBIT_SEATS:,}")
    font = base64.b64encode((ROOT / "inter.woff2").read_bytes()).decode()
    license_text = (ROOT / "INTER-LICENSE.txt").read_text()
    html = html.replace("__FONT__", font).replace("__LICENSE__", license_text)
    require("__HISTORY__" in html, "Missing template marker")
    html = html.replace("__HISTORY__", payload)
    if snapshot:
        save(HISTORY / f"{day['date']}.json", json.dumps(snapshot, separators=(",", ":")) + "\n")
    save(ROOT / "index.html", html)
    print(f'Snapshot {day["date"]}, {len(html):,} characters')


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--offline", action="store_true", help="Render saved aggregates only")
    source.add_argument("--release", type=Path, help="Local copy of a public Stakalytics release")
    parser.add_argument("--max-age-days", type=int, help="Fail if the release is too old")
    parser.add_argument("--check-spec", action="store_true", help="Check the reviewed EIP-8558 against upstream before building")
    args = parser.parse_args()
    if args.check_spec:
        if args.offline:
            parser.error("--check-spec needs network access")
        check_spec()
    if args.offline and args.max_age_days is not None:
        parser.error("--max-age-days needs a release")
    snapshot = None if args.offline else release(args.release, args.max_age_days)
    checked = None if args.offline or args.release else datetime.now(timezone.utc).date().isoformat()
    build(snapshot, checked)

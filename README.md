# pq-orbit-diversity-sim

[Open the simulator](https://ladidan.github.io/pq-orbit-diversity-sim/)

A preliminary simulation of Ethereum's proposed pq-orbit voting core. Compare a dated snapshot of public validator balances with two consolidation scenarios. The page shows which groups cross voting thresholds and what the proposal could mean for solo stakers.

The sun or moon button switches themes. The page opens in dark mode by default and remembers the visitor's choice in the browser.

## Publish on demand

GitHub Pages serves [one self-contained page](docs/index.html) from `main` → `/docs`. There is no scheduled job, server process, database, API key or visitor tracking. Only changes to the published page affect the displayed snapshot.

To refresh, open a terminal in the project directory on a machine with Python 3.10 or later and GitHub push access. Run this from a clean, up-to-date `main` branch.

```sh
./publish.sh
```

The [script](publish.sh) compares EIP-8558 with the reviewed draft, fetches the latest public Stakalytics release, verifies checksums and totals, builds the page and runs the tests. If the page changed, it commits and pushes only `docs/index.html`. GitHub Pages then publishes the change. A failed data or model check leaves the published page in place.

For initial setup choose **Settings → Pages → Deploy from a branch → main → /docs → Save**. The [optional Actions workflow](pages.yml.example) is inactive. To switch to a manual GitHub button, move it to `.github/workflows/pages.yml`, select GitHub Actions as the Pages source, then use **Actions → Publish pq-orbit-diversity-sim → Run workflow** for each release.

## When to refresh

- **The proposal changes.** Review the [EIP-8558 file history](https://github.com/ethereum/EIPs/commits/master/EIPS/eip-8558.md). Any change to that file, even an editorial one, pauses the next publish. Check the rules, update the model, tests and explanations as needed, then change `EIP_REVISION` in [build.py](build.py) and the draft links below. Run the refresh again.
- **Before sharing new results.** Consolidations can change who gets seats even if labels stay the same. The date on the page shows when balances were measured. A new build rejects a [source release](https://pintail.xyz/staking/treemap/data/dataset/manifest.json) older than four days. If a download or checksum fails, retry later.
- **The fork timeline changes.** Revisit the dates and benchmarks in [projections.csv](projections.csv). Once the snapshot reaches the target date for Izar, the page hides the projections.

## Run locally

With Python 3.10 or later, build from the bundled snapshot and open `index.html` in a browser.

```sh
python3 -I build.py --offline
python3 -m unittest -v
```

For a fresh build, replace the first command with `python3 -I build.py --check-spec --max-age-days 4`. Local refreshes save dated aggregates in `history/`.

## Model

The [published draft of EIP-8558](https://github.com/ethereum/EIPs/blob/92808c5065daa5690cd46c1e6973bd30e8ae6be2/EIPS/eip-8558.md) defines 6,144 core and 2,048 orbit seats. The dashboard models a fresh initial selection, assuming all active validators qualify and register. Exit and slashing flags are missing from the source. It skips subsequent churn, incumbency and changing checkpoint membership.

[Stakalytics (pintail.xyz/staking)](https://pintail.xyz/staking/treemap/) publishes active validators and [allocator labels](https://pintail.xyz/staking/treemap/data/dataset/README.md) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The build checks file hashes and counts. Use `--release PATH` for an archived public release. The generated page includes only the latest snapshot and allocator-level results. Dated aggregates stay on disk.

The smallest core balance also appears in USD. Each online refresh takes the opening [Coinbase ETH-USD price](https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-candles) for the UTC minute of the validator snapshot. All scenarios use that price, including future projections. The conversion has no effect on selection or voting weight. If no quote matches the snapshot, the page shows ETH alone. The browser never contacts Coinbase.

Rank validators by effective balance. At a tie, each candidate gets the same expected fraction of a seat. A particular seed may give different results. Divide stored weight, seats and inferred totals by the tie count. Thresholds use unrounded numerators and the full core denominator, including unattributed stake. An allocator can span independent signers. Labels can be inferred or revised.

When all seats are tied and a group is within one percentage point of a threshold, the simulator computes the probability of crossing it in the first draw. It fixes the leading allocators by expected stake before drawing. The number of their validators selected follows a hypergeometric distribution, assuming uniform selection without replacement. The denominator includes unattributed validators. For example, in the December 14 snapshot, with 6,341 candidates among 9,529, the chance of winning at least 4,096 of 6,144 seats is 37.5%. This measures combined stake. It makes no prediction about how those validators vote.

### Public consolidation cases

**Mainnet today** ranks named allocators by their share of all active stake on the snapshot date. The baseline stays fixed across scenarios. **Snapshot balances** simulates the proposed core using the same balances without further consolidations. Each side ranks allocators independently and includes unattributed stake in its denominator. Core coverage and voting concentration can change in different directions.

[projections.csv](projections.csv) stores the historical request window and three target dates for the simulation. The timeline uses Glamsterdam on January 26, 2027, Heze on May 1, 2027 and Izar on September 1, 2027. The snapshot scenario always displays the current 2,048 ETH cap and preserves the previous cap choice for projections. Both projections start from the same snapshot. These dates are scenario inputs.

- **Base case** uses an average of about 2,095 consolidations a day to estimate a daily allowance of 67,055 ETH. Count completed and pending consolidations across all labels in the public request data for September 15 through December 13 inclusive. The [reference window](projections.csv) contains 188,592 distinct sources grouped by the date of their first valid request. Estimate 32 ETH per source, divide by 90 full days and round once. Request pace approximates throughput. The dates are fixed and the window does not roll when the snapshot is refreshed.
- **Optimistic case** uses the full ordinary consolidation allowance while eligible balances remain. Before [Glamsterdam](https://ethereum.org/roadmap/glamsterdam/), the model subtracts 256 ETH per epoch from active ETH divided by 65,536 and rounded down. From the target fork date, [EIP-8061](https://eips.ethereum.org/EIPS/eip-8061) removes that subtraction. The [Gloas rules](https://github.com/ethereum/consensus-specs/blob/ca97b3d0a31d40af10f3ea8278f596d368e294df/specs/gloas/beacon-chain.md#modified-get_consolidation_churn_limit) and [mainnet parameters](https://github.com/ethereum/consensus-specs/blob/ca97b3d0a31d40af10f3ea8278f596d368e294df/configs/mainnet.yaml) give 419 and 675 ETH per epoch respectively for the December 14 snapshot. At 225 epochs per day, that is 94,275 and 151,875 ETH per day. Each refresh recalculates both limits from snapshot stake. Base keeps its observed demand assumption. Mass consolidations at Izar consume no ordinary churn.

### Higher cap and mass consolidations

The 2,048 ETH comparison keeps the current cap and ordinary queue throughout. Selecting 8,192 ETH in a projection exposes two independent choices. Each simulation stops at the initial core draw, immediately after the target date for Izar (I*).

- **Heze (H*) start.** This alternative raises the cap on May 1, 2027 for comparison. The higher cap still needs a hard fork. The model caps balances at 2,048 ETH until H*, then allows regular consolidations up to 8,192 ETH until Izar. This is the default higher-cap experiment.
- **Izar (I*) start.** The current cap lasts through the ordinary phase. The higher cap first applies to the preregistered batch. This follows the separation between [registration in Heze](https://github.com/ethereum/consensus-specs/pull/5987) and [processing at the PQ fork](https://github.com/ethereum/consensus-specs/pull/5989) being discussed. With no batch the result matches the 2,048 ETH comparison.
- **Mass consolidations at Izar.** Under the [draft transition rules](https://github.com/ethereum/EIPs/blob/92808c5065daa5690cd46c1e6973bd30e8ae6be2/EIPS/eip-8558.md#maximum-effective-balance), eligible preregistered consolidations happen once before the first core is chosen and consume no ordinary churn. The simulation tests 0%, 50% and 100% of each group's remaining source ETH in the packing plan. The default is 0% because the public snapshot does not measure intentions. At 50%, whole validators may leave some of the budget unused. At 100%, all planned transfers succeed. It tests an extreme case. Actual participation and the best possible packing are unknown.

The [December 15 PQ-CL discussion](https://github.com/ethereum/eth-rnd-archive/blob/cbe7a566b141650ea6e95c1e0f11fde106a2d24c/pq-cl/_threads/Add%20support%20for%20PQ%20registration%20consolid/2026-12-15.json#L404-L428) also considers processing requests from the regular queue in bulk at the fork. This dashboard follows the PQ registration route in EIP-8558. Under its [fork transition rules](https://github.com/ethereum/EIPs/blob/92808c5065daa5690cd46c1e6973bd30e8ae6be2/EIPS/eip-8558.md#fork-transition), pending regular requests keep their order and the usual churn limit applies to subsequent consolidations.

Update the target dates for G*, H* and I* in [projections.csv](projections.csv) if the timetable changes. An existing snapshot after the target date for H* gets no retroactive allowance. The input validator accounts still have a maximum of 2,048 ETH. Review the parser and the scenarios once a higher cap is actually live.

### How consolidations are counted

Keep total effective ETH fixed. Group only known validators sharing the same withdrawal address, operator and allocator. Hold unlabelled stake fixed. Apply the same rules to every group. Neither pace models any organisation's plans.

1. For each ordinary phase, add the daily budgets from its first day through the day before the next phase. The new rate applies for the entire day of the targeted fork. Unused capacity before a cap increase expires. Below the higher cap, allocate that budget proportionally to 0x01 stake, consolidating the smallest keys into the largest compatible targets. An eligible source can upgrade to become a target. Existing 0x02 keys only receive stake in this phase.
2. Once 8,192 ETH applies, allow both 0x01 and 0x02 sources. Within each group, take the largest compounding key as the target and add the largest remaining compounding key if it fits, otherwise try the smallest. Fill spare room with whole 0x01 balances. During ordinary processing, remaining 0x01 keys may upgrade to form additional targets. Allocate the ordinary budget pro rata across each group's planned source ETH, skipping sources that exceed the remaining allowance. A fresh plan is built for Izar from the balances left by regular consolidations. At Izar only existing compounding targets qualify.
3. Each source goes to one target, and no target feeds another in the same pass. Four 2,048 ETH keys can leave one 8,192 ETH key. The 6,144 ETH transferred counts against ordinary churn or is exempt when preregistered for Izar. The dashboard counts the three 2,048 ETH source keys. If a validator receives ETH before Izar and consolidates its balance into another validator at Izar, the ETH it received counts in both totals. Total stake stays the same.
4. Recompute the initial core from the resulting balances. Hover or tap an allocator to compare expected seats with the snapshot. At 2,048 ETH, the 6,144 seats can hold at most 12,582,912 ETH. Once filled, additional consolidation can still change which validators enter. The orbit wait time uses the remaining validator count, uniform sampling and 384 seconds per epoch.

The plans assume permission, eligibility and timely finalized registrations with the target registered first. They omit queue delays, invalid or overlapping requests, reward accrual, exits, post-fork churn and stake above the cap. Earlier consolidations can consume targets that would otherwise be available at Izar. Results depend on packing order and should be read as comparisons. Public labels do not establish signing control.

The embedded [Inter](https://rsms.me/inter/) Latin variable font is distributed under the [SIL Open Font License](INTER-LICENSE.txt).

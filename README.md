# pq-orbit-diversity-sim

[Open the dashboard](https://ladidan.github.io/pq-orbit-diversity-sim/)

How much of Ethereum's stake would the 5,120 validators in the proposed pq-orbit core represent? How many allocators would it take to exceed one third or one half of the vote, or reach two thirds?

The simulator compares **mainnet today** with the initial core under [draft EIP-8558](https://github.com/ethereum/EIPs/blob/29924da5c9bda1e8d953e63407aa260d551a6892/EIPS/eip-8558.md). It uses the [Izar v1.7.5 seat counts](https://github.com/ethereum/consensus-specs/blob/v1.7.5/configs/mainnet.yaml#L162-L164) of 5,120 core and 1,024 orbit validators per epoch.

It ranks allocators by active stake on mainnet and by core stake in each scenario. Both totals include unattributed ETH. An allocator can use several independent operators, so a shared label doesn't establish voting control.

## Scenarios

The starting scenario uses the recent consolidation pace, base migration assumptions and no mass consolidations. The dates and migration rates are hypothetical.

1. **Before Izar**, regular consolidations stop, follow the recent pace (about 2,095 per day at 32 ETH each), or use the full allowance. The model assumes [EIP-8061](https://eips.ethereum.org/EIPS/eip-8061) takes effect at Glamsterdam and keeps the 2,048 ETH cap until Izar.
2. **Migration** uses the author's [illustrative rates](participation.csv) for Stress, Base and Optimistic. Each allocator has a rounded stake target. The remaining labels and unattributed ETH use the default rate. The model samples whole validators across balance sizes or takes the largest balances first where specified. The network share is an output. The rates do not represent provider commitments.
3. **At Izar**, the model allows both 0x01 and 0x02 validators to receive stake. It assumes recipients [register their own PQ keys first](https://github.com/ethereum/consensus-specs/blob/v1.7.5/specs/heze/beacon-chain.md#L536-L598) and opt into an [8,192 ETH limit](https://github.com/ethereum/consensus-specs/blob/v1.7.5/specs/izar/fork.md#L56-L69). The model groups migrating validators by withdrawal address, operator and allocator. It applies the selected percentage to the ETH that can move in whole transfers within each group. The [fork specification](https://github.com/ethereum/consensus-specs/blob/v1.7.5/specs/izar/fork.md#L168-L235) also allows partial transfers and handles queued requests first. The model omits both.

The simulator selects the largest eligible validators after migration and averages across ties at the cutoff. The two core percentages divide the same ETH by pre-fork stake and by stake still active after Izar. Orbit waits assume a registered validator outside the core.

## Run locally

Open [docs/index.html](docs/index.html) in a browser to review the current build. It works offline.

To rebuild `index.html` locally, use Python 3.10 or later from the repository root.

```sh
python3 -I build.py --offline
python3 -m unittest -v
```

The offline build uses the newest local snapshot in `history/`, which can be older than the published page. To refresh locally without publishing, run `python3 -I build.py --check-spec --max-age-days 7`.

## Code and data

- [build.py](build.py) checks the public data, simulates consolidations and selects the core. [projections.csv](projections.csv) sets the historical sample and target fork dates.
- [participation.csv](participation.csv) uses five percentage point increments. After changing it, rebuild from the public validator data before using offline mode again.
- [template.html](template.html) calculates voting thresholds and renders the charts. Edit it to change the page.
- [Stakalytics](https://pintail.xyz/staking/treemap/data/dataset/README.md) provides validator balances and labels under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Coinbase supplies the optional USD conversion at the snapshot time. [Inter](INTER-LICENSE.txt) is bundled under the SIL Open Font License.

## Publish

With push access, run `./publish.sh` from a clean, up-to-date `main` branch. It fetches fresh data, runs the tests and pushes only [docs/index.html](docs/index.html) if it changed. GitHub Pages serves `main` from `/docs`.

The script checks [Pintail](https://pintail.xyz/staking/treemap/data/dataset/manifest.json) and its [GitHub source](https://github.com/pintail-xyz/staking/tree/main/treemap/data/dataset) and uses the newest available validator data. The header shows when the simulation last changed. Hover over the date or tap it to see the balance date and the last successful Pintail check in UTC.

The script warns after four days and rejects new releases with balances over seven days old. It can still recheck the published release if the epoch, release timestamp and both file checksums match.

If EIP-8558 changes, publishing pauses. [Review the changes](https://github.com/ethereum/EIPs/commits/master/EIPS/eip-8558.md), revise the model and documentation as needed, then update `EIP_REVISION` in [build.py](build.py) and the draft link above.

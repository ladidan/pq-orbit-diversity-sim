# pq-orbit-diversity-sim

[Open the dashboard](https://ladidan.github.io/pq-orbit-diversity-sim/)

How much of Ethereum's stake would the 5,120 validators in the proposed pq-orbit core represent? How many allocators would it take to exceed one third or one half of the vote, or reach two thirds?

The simulator compares **mainnet today** with the initial core under [draft EIP-8558](https://github.com/ethereum/EIPs/blob/29924da5c9bda1e8d953e63407aa260d551a6892/EIPS/eip-8558.md). It uses the [Izar v1.7.5 seat counts](https://github.com/ethereum/consensus-specs/blob/v1.7.5/configs/mainnet.yaml#L162-L164) of 5,120 core and 1,024 orbit validators per epoch.

It ranks allocators by active stake on mainnet and by core stake in each scenario. Both totals include unattributed ETH. An allocator can use several independent operators, so a shared label doesn't establish voting control.

## Scenarios

| Scenario | Consolidation pace |
| --- | --- |
| Current balances | No further consolidations. |
| Base case | About 2,095 consolidations a day, based on a fixed 90-day sample and 32 ETH per request. |
| Optimistic case | Full regular consolidation allowance, assuming [EIP-8061](https://eips.ethereum.org/EIPS/eip-8061) takes effect at Glamsterdam. |

Both projections hold total stake constant and test a 2,048 ETH cap or a hypothetical 8,192 ETH cap from Heze or Izar. With the higher cap, the simulator also tests mass consolidations at Izar. Only validators sharing a withdrawal address, operator and allocator can consolidate together.

The model assumes all active validators qualify and register. It averages over ties at the cutoff. See **Methodology** on the dashboard for details.

## Run locally

Open [docs/index.html](docs/index.html) in a browser for the published version. It works offline.

To rebuild `index.html` locally, use Python 3.10 or later from the repository root.

```sh
python3 -I build.py --offline
python3 -m unittest -v
```

The offline build uses the newest local snapshot in `history/`, which can be older than the published page. To refresh locally without publishing, run `python3 -I build.py --check-spec --max-age-days 7`.

## Code and data

- [build.py](build.py) checks the public data, simulates consolidations and selects the core. [projections.csv](projections.csv) sets the historical sample and target fork dates.
- [template.html](template.html) calculates voting thresholds and renders the charts. Edit it to change the page.
- [Stakalytics](https://pintail.xyz/staking/treemap/data/dataset/README.md) provides validator balances and labels under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Coinbase supplies the optional USD conversion at the snapshot time. [Inter](INTER-LICENSE.txt) is bundled under the SIL Open Font License.

## Publish

With push access, run `./publish.sh` from a clean, up-to-date `main` branch. It fetches fresh data, runs the tests and pushes only [docs/index.html](docs/index.html) if it changed. GitHub Pages serves `main` from `/docs`.

The script checks [Pintail](https://pintail.xyz/staking/treemap/data/dataset/manifest.json) and its [GitHub source](https://github.com/pintail-xyz/staking/tree/main/treemap/data/dataset) and uses the newest available validator data. The header shows when the simulation last changed. Hover over the date or tap it to see the balance date and the last successful Pintail check in UTC.

The script warns after four days and rejects new releases with balances over seven days old. It can still recheck the published release if the epoch, release timestamp and both file checksums match.

If EIP-8558 changes, publishing pauses. [Review the changes](https://github.com/ethereum/EIPs/commits/master/EIPS/eip-8558.md), revise the model and documentation as needed, then update `EIP_REVISION` in [build.py](build.py) and the draft link above.

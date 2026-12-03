# omie-trader

The EGX Trader (ADR 0048, `docs/design/egx-trader.md`): daily setups,
evidenced BUY/SELL signals, trade plans (entry, stop, target) and historical
replays, over OMIE's own private EGX data. Every signal carries how often the
same setup worked before, the base rate it must beat, and its inputs. Nothing
executes orders.

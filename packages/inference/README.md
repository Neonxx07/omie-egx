# omie-inference

Multiple-testing correction. **Not a research engine** — it produces no
estimate of its own. It reads the experiment log and tells you how much of
an apparent result is explained by how hard you looked.

- **Deflated Sharpe Ratio** (Bailey & López de Prado 2014)
- **Probability of Backtest Overfitting** via CSCV (Bailey et al. 2017)
- **Harvey, Liu & Zhu** t > 3.0 hurdle (ADR 0028)

The trial count is always read from `core.trials`, never accepted as an
argument. See that module for why.

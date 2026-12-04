# Procurement scenario analysis

The scenario engine compares the purchase proposal under transparent what-if shocks.
It is a deterministic sensitivity analysis; it does not assign probabilities to scenarios.

## Included scenarios

- Baseline: current supplier terms and observed daily demand.
- Demand +20%: scales average daily demand and standard deviation by 1.20.
- Lead time +25%: increases supplier lead times by 1.25.
- Purchase price +10%: increases supplier unit costs by 1.10.
- Combined stress: applies demand, lead-time and purchase-price shocks together.

Each scenario is recalculated twice: once without a budget to show unconstrained purchase value,
and once with the selected budget to show spendable lines, blocked MOQ-compliant lines, total units,
overdue inbound quantity and missing supplier-term coverage.

Multipliers must be positive. Scenarios use the same open-order eligibility, supplier selection,
MOQ, pack-multiple and P1-P4 budget allocation rules as the base procurement planner.

Use these results to understand sensitivity and budget pressure, not as a probability forecast.
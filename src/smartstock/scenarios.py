from __future__ import annotations

import pandas as pd

from .procurement import build_procurement_plan

DEFAULT_SCENARIOS = [
    {'scenario': 'Базовый', 'demand_factor': 1.0, 'lead_time_factor': 1.0, 'unit_cost_factor': 1.0},
    {'scenario': 'Спрос +20%', 'demand_factor': 1.2, 'lead_time_factor': 1.0, 'unit_cost_factor': 1.0},
    {'scenario': 'Срок поставки +25%', 'demand_factor': 1.0, 'lead_time_factor': 1.25, 'unit_cost_factor': 1.0},
    {'scenario': 'Цена закупки +10%', 'demand_factor': 1.0, 'lead_time_factor': 1.0, 'unit_cost_factor': 1.1},
    {'scenario': 'Комбинированный стресс', 'demand_factor': 1.2, 'lead_time_factor': 1.25, 'unit_cost_factor': 1.1},
]

SCENARIO_COLUMNS = [
    'scenario', 'demand_factor', 'lead_time_factor', 'unit_cost_factor',
    'unconstrained_order_value', 'budgeted_order_value', 'budget_blocked_lines',
    'proposed_lines', 'order_quantity', 'overdue_inbound_qty', 'missing_terms_lines',
]

def run_procurement_scenarios(
    replenishment: pd.DataFrame,
    supplier_terms: pd.DataFrame,
    open_purchase_orders: pd.DataFrame,
    inventory_priority: pd.DataFrame | None = None,
    budget: float | None = None,
    scenarios: list[dict] | None = None,
) -> pd.DataFrame:
    """Compare procurement proposals under transparent demand, lead-time and cost shocks."""
    results = []
    for scenario in scenarios or DEFAULT_SCENARIOS:
        demand_factor = float(scenario['demand_factor'])
        lead_factor = float(scenario['lead_time_factor'])
        cost_factor = float(scenario['unit_cost_factor'])
        if min(demand_factor, lead_factor, cost_factor) <= 0:
            raise ValueError('Scenario multipliers must be greater than zero')
        stressed_replenishment = replenishment.copy()
        for column in ('avg_daily_demand', 'daily_demand_std'):
            stressed_replenishment[column] = pd.to_numeric(stressed_replenishment[column], errors='coerce') * demand_factor
        stressed_terms = supplier_terms.copy()
        if not stressed_terms.empty:
            stressed_terms['lead_time_days'] = pd.to_numeric(stressed_terms['lead_time_days'], errors='coerce') * lead_factor
            stressed_terms['unit_cost'] = pd.to_numeric(stressed_terms['unit_cost'], errors='coerce') * cost_factor
        unconstrained = build_procurement_plan(
            stressed_replenishment, stressed_terms, open_purchase_orders, inventory_priority, budget=None
        )
        constrained = build_procurement_plan(
            stressed_replenishment, stressed_terms, open_purchase_orders, inventory_priority, budget=budget
        )
        results.append({
            'scenario': scenario['scenario'],
            'demand_factor': demand_factor, 'lead_time_factor': lead_factor, 'unit_cost_factor': cost_factor,
            'unconstrained_order_value': float(unconstrained['order_value'].sum()) if not unconstrained.empty else 0.0,
            'budgeted_order_value': float(constrained['order_value'].sum()) if not constrained.empty else 0.0,
            'budget_blocked_lines': int(constrained['budget_status'].eq('BUDGET_BLOCKED').sum()) if not constrained.empty else 0,
            'proposed_lines': int(constrained['order_qty'].gt(0).sum()) if not constrained.empty else 0,
            'order_quantity': int(constrained['order_qty'].sum()) if not constrained.empty else 0,
            'overdue_inbound_qty': float(constrained['overdue_inbound_qty'].sum()) if not constrained.empty else 0.0,
            'missing_terms_lines': int(constrained['budget_status'].eq('MISSING_TERMS').sum()) if not constrained.empty else 0,
        })
    return pd.DataFrame(results, columns=SCENARIO_COLUMNS)
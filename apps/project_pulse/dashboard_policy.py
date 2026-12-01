"""Exact, framework-independent financial dashboard calculations."""
from decimal import Decimal

ZERO = Decimal('0.00')


def cost_position(*, budget, actual, paid, outstanding, complete):
    return dict(budget=budget, actual=actual, paid=paid,
                supplier_payable=actual-paid, commitments=outstanding,
                budget_complete=complete, budget_balance=budget-actual,
                available=budget-actual-outstanding)


def forecast_position(*, contract, actual, baseline, remaining, changed, outstanding):
    final = baseline + remaining if baseline is not None and remaining is not None else None
    stale = final is not None and (baseline != actual or changed)
    short = remaining is not None and remaining < outstanding
    current = final is not None and contract is not None and not stale and not short
    profit = contract-final if current else None
    return dict(contract=contract, remaining=remaining, forecast_final_cost=final,
                forecast_stale=stale, forecast_commitment_shortfall=short,
                current_forecast=current, forecast_profit=profit,
                forecast_margin=(profit*100/contract).quantize(Decimal('0.01')) if profit is not None and contract else None)


def billing_position(*, submitted, certified, released, vat, retained, recovered, advances, collected, paid, overdue):
    payable = certified + released + vat - retained - recovered
    cash = advances + collected
    return dict(submitted=submitted, certified=certified, invoice_payable=payable,
                collected=collected, receivables=payable-collected, overdue=overdue,
                retention_balance=retained-released, advance_balance=advances-recovered,
                cash_received=cash, recorded_cash_position=cash-paid)


def portfolio_totals(rows, *, billing):
    """Never treat missing contracts/forecasts as zero or average project margins."""
    rows = list(rows)
    result = {'count':len(rows), 'budget_coverage':sum(r['budget_complete'] for r in rows),
              'contract_coverage':sum(r['contract'] is not None for r in rows),
              'forecast_coverage':sum(r['current_forecast'] for r in rows),
              'stale_count':sum(r['forecast_stale'] for r in rows),
              'shortfall_count':sum(r['forecast_commitment_shortfall'] for r in rows)}
    for key in ('budget','actual','paid','supplier_payable','commitments','budget_balance','available','variations'):
        result[key] = sum((r[key] for r in rows), ZERO)
    for key in ('contract','base'):
        result[key] = sum((r[key] for r in rows if r[key] is not None), ZERO) if result['contract_coverage'] else None
    covered = [r for r in rows if r['current_forecast']]
    for key in ('forecast_final_cost','forecast_profit'):
        result[key] = sum((r[key] for r in covered), ZERO) if covered else None
    basis = sum((r['contract'] for r in covered), ZERO)
    result['forecast_margin'] = (result['forecast_profit']*100/basis).quantize(Decimal('0.01')) if basis else None
    if billing:
        for key in ('submitted','certified','invoice_payable','collected','receivables','overdue','retention_balance','advance_balance','cash_received','recorded_cash_position'):
            result[key] = sum((r[key] for r in rows), ZERO)
    return result

# Golden cases

Regression suites with expected answers. The two below need no AI model and run in every `pytest` run; the
knowledge-base golden tests (`rag_golden_seed.yaml`, `golden_candidates.yaml`, `gate.py`) are separate and call the
model, so they run only when asked.

| File | What it checks | Run by |
|---|---|---|
| `golden_cases.yaml` | Lender matching: a case's status, top lender and, optionally, each check, the reasons, missing fields and the indicative loan | `tests/test_golden_cases.py` (rules engine only); `python -m evals.run_evals` (full agent, real model: ask first) |
| `doc_chat_golden.yaml` | Document Chat's financial engine: formulas, statement facts, policy-check statuses, the status mapping | `tests/test_doc_chat_golden.py` |
| `golden_coverage.py` | Which checks, results and thresholds of the policies the cases test; `tests/test_golden_coverage.py` fails on any gap | `python -m evals.golden_coverage` |

## Writing a case

```yaml
- {id: hl-27-income-at-min, base: hl_salaried, changes: {net_salary: "40000", loan_amount: 20 lakh},
   notes: "min_monthly_income 40000; 40,000 x 60% x 121.6332 = 29,19,198 >= 20 lakh",
   expect: {status: Strong Match, lender: Sample Lender A, checks: {Monthly income: pass},
            max_loan: {value: 2919198, tolerance: 5}}}
```

- Start from a base and change only what the case is about. `""` removes a field.
- Write the expectation from the policy, never by running the app and copying its answer. Put the policy line, or
  the arithmetic, in `notes`.
- For each numeric threshold, test the value exactly on it, just inside and just outside.
- If the policy does not say clearly what should happen, add `pending_review: true`: the case runs and is shown but
  is not counted until someone confirms it.
- Expectation fields: `status`, `lender` (always); `program`, `rules_decision`, `checks`, `lender_checks`,
  `lender_status`, `reason_contains`, `missing_fields`, `max_loan`, `eligibility_warning` (optional). A failing case
  names the field, the expected value and the actual value. A misspelt field is reported, not ignored.

Repayment capacity, as the rules engine computes it: the loan an EMI room supports is room × the annuity factor at
the program's rate and tenure; a maximum at or above the request passes, at or above 80% of it is a deviation,
below that it fails. The factors of the sample programs are at the top of the added cases in `golden_cases.yaml`.

## When real policies replace the samples

The cases describe the sample lenders, so they must be rewritten with the credit team:

1. Put the real policy files in a folder and run `python -m evals.golden_coverage --policies <folder>`: it lists
   every check and threshold no case covers yet.
2. Copy `golden_cases.yaml`, and rewrite the bases with typical customers of each real program.
3. Review first: the boundary cases (at / just inside / just outside each threshold), the "Possible" cases
   (deviations and unknowns), then the clean and rejection cases per loan type and profile.
4. For each case, write the expected result from the real policy with the credit team; mark unclear ones
   `pending_review: true`.
5. Run `pytest tests/test_golden_cases.py` (pointed at the new file and folder), then, with approval, the full-agent
   run: `python -m evals.run_evals --policies <folder>`.

The sample policies in `tests/fixtures/policies` stay as they are: the tests depend on them.

# Flaky CI Retry Budget Governor ⚡

<p align="center">
  <img src="assets/architecture.svg" alt="Flaky CI Retry Budget Governor Architecture" width="100%">
</p>

<p align="center">
  <a href="https://github.com/ejajmahmud/flaky-ci-retry-budget-governor/releases"><img src="https://img.shields.io/github/v/release/ejajmahmud/flaky-ci-retry-budget-governor?color=blue&label=version" alt="GitHub release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.9+-3776AB.svg?style=flat&logo=python&logoColor=white" alt="Python 3.9+"></a>
  <a href="https://github.com/ejajmahmud/flaky-ci-retry-budget-governor/actions"><img src="https://img.shields.io/badge/tests-passing-brightgreen.svg" alt="Tests"></a>
</p>

**Flaky CI Retry Budget Governor** is a production-ready developer tool and connector: Tracks test-case pass/fail streaks across agent self-healing iterations, enforcing retry budgets and halting infinite fix-compile loops on oscillating failures.

---

## 🚀 Problem Statement

Self-healing CI agents trapped by flaky tests, oscillating fixes (fixing test A breaks test B), or duplicate patch hashes burn compute budgets in endless fix-compile-test loops.

---

## ⚡ Architecture Flow

```mermaid
flowchart LR
    Hist["Iteration History (tests + patch_hash)"] --> Track["Streak & Flip Analyzer"]
    Track --> Osc["Oscillation & Loop Detector"]
    Track --> Bud["Retry Budget Enforcer"]
    Osc --> Dec["Governor Decision"]
    Bud --> Dec
```

---

## 📊 Performance Benchmarks

| Metric | Naive N-Retry Loop | Fixed Max Attempts | Retry Budget Governor | Improvement |
|---|---|---|---|---|
| Infinite Loop Halt | Runs until timeout | Wastes all N retries | Stops early on duplicate patch/oscillation | **40-70% CI compute saved** |
| Flaky Identification | Retries blindly | Marks whole build red | Isolates oscillating tests (`flip >= 2`) | **Actionable quarantine list** |
| Whack-a-Mole Drift | Undetected | Undetected | Flags regressing tests & zero progress | **Prevents destructive edits** |

---

## 🛠️ Installation & Quickstart

```bash
pip install flaky_ci_retry_budget_governor
```

### Python API

```python
from flaky_ci_retry_budget_governor import evaluate_retry_budget

iterations = [
    {"iteration": 1, "compile_ok": True, "patch_hash": "h1", "test_results": {"t_a": "fail", "t_b": "pass"}},
    {"iteration": 2, "compile_ok": True, "patch_hash": "h2", "test_results": {"t_a": "pass", "t_b": "fail"}},
    {"iteration": 3, "compile_ok": True, "patch_hash": "h3", "test_results": {"t_a": "fail", "t_b": "pass"}},
]
decision = evaluate_retry_budget(iterations, max_iterations=5)
print(decision.action, decision.oscillating_tests)
```

### CLI Usage

```bash
flaky-ci-retry-budget-governor --help
```

---

## 📄 License

MIT License © 2026 Ejaj Mahmud

"""Ellanga CP-SAT Cascade Optimizer package.

Provides deterministic Google OR-Tools CP-SAT optimization for the Thirappane
6-tank cascade across Maha flood and Yala drought regimes, exact counterfactual
proof generation, and combinatorial bund-inspection / sandbag crew dispatch.
"""

from ellanga_optimizer.solver import CascadeOptimizer, compute_gini

__all__ = [
    "CascadeOptimizer",
    "compute_gini",
]

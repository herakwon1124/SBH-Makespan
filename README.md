# SBH-Makespan

A Python implementation of the Shifting Bottleneck Heuristic (SBH)
for job shop makespan minimization, based on Sections 3.2, 7.1,
and 7.2 of Michael L. Pinedo's *Scheduling: Theory, Algorithms,
and Systems*.

The implementation uses Branch and Bound to solve single-machine subproblems and is designed for integration with [LEKIN](https://github.com/mpinedo170/Lekin_Python).

## Problem formulation

| Problem | Objective |
| --- | --- |
| $J_m \Vert C_{\max}$ | Minimize the overall makespan |
| $1\mid r_j\mid L_{\max}$ | Minimize maximum lateness on a single machine |

Each single-machine subproblem is defined by the release time $r_j$, processing time $p_j$, and artificial due date $d_j$ of each operation.

$$d_j=C_{\max}(G)-q_j, \qquad L_{\max}=\max_j(C_j-d_j)$$

Here, $G$ is the current precedence graph and $q_j$ is the longest remaining processing time after operation $j$ completes.

## Algorithm

```mermaid
flowchart TD
    A[Build precedence graph] --> B[Update release times and due dates]
    B --> C[Solve unfixed machine subproblems]
    C --> D[Select and fix the bottleneck]
    D --> E[Reoptimize previously fixed machines]
    E --> F{All machines fixed?}
    F -->|No| B
    F -->|Yes| G[Return schedule]
```

At each iteration, the algorithm selects the unfixed machine with the largest optimal $L_{\max}$:

$$
k^{\ast} = \arg\max_{k\in U} L_{\max}^{\ast}(k)
$$

where $U$ is the set of unfixed machines. The selected sequence is added to the precedence graph, and previously fixed machines are reconsidered.

### Branch and Bound

Each single-machine subproblem is solved using a custom Branch-and-Bound algorithm. The initial upper bound is obtained from an EDD (Earliest Due Date) sequence.

| Bound | Description |
| --- | --- |
| LB1 | Maximum lateness of the fixed prefix |
| LB2 | Earliest completion of remaining operations, ignoring machine competition |
| LB3 | EDD relaxation, ignoring remaining release times |

$$LB=\max(LB_1,LB_2,LB_3)$$

Lower bounds are computed at each search node. The upper bound is updated whenever a better complete sequence is found. A node is pruned when $LB\geq UB$.

### Precedence graph and reoptimization

The graph represents job precedence constraints and fixed machine sequences. Release times are computed through a forward pass, and tail times through a backward pass in topological order.

During reoptimization, the machine arcs of a previously fixed machine are temporarily removed and its subproblem is solved again. The new sequence is accepted only if it is acyclic and improves the overall makespan:

$$
C_{\max}(G_{\mathrm{new}}) \lt C_{\max}(G_{\mathrm{old}})
$$

Otherwise, the previous sequence is restored.

## Implementation

The implementation is contained in [`sbh_basic.py`](sbh_basic.py).

| Function | Description |
| --- | --- |
| `solve_lmax_subproblem()` | Solve a single-machine subproblem using Branch and Bound |
| `select_bottleneck()` | Identify the next bottleneck machine |
| `build_precedence_graph()` | Construct the initial precedence graph |
| `update_operation_timing()` | Update release times, tails, and artificial due dates |
| `reoptimize_fixed_machines()` | Reoptimize previously fixed machines |
| `run_shifting_bottleneck()` | Execute the SBH procedure |
| `schedule()` | Return a LEKIN-compatible schedule |

## Usage

```bash
git clone https://github.com/herakwon1124/SBH-Makespan.git
cd SBH-Makespan
```

With `lekinpy` installed and a valid LEKIN system object prepared:

```python
from sbh_basic import schedule

result = schedule(system, parameters={"trace": False}, context=None)
```

Set `trace=True` to inspect the search process. The returned `Schedule` object contains machine sequences and operation start and completion times.

## Scope

This implementation uses one machine per workcenter, one reoptimization pass per iteration, and no delayed precedence constraints or sequence-dependent setup times. Cycles are detected when fixing machine sequences. Single-machine searches are exact when completed, while the overall SBH does not guarantee global optimality.

## References

- Pinedo, M. L. *Scheduling: Theory, Algorithms, and Systems*. Springer. Sections 3.2, 7.1, and 7.2.
- Adams, J., Balas, E., & Zawack, D. (1988). The shifting bottleneck procedure for job shop scheduling. *Management Science*, 34(3), 391–401. [DOI](https://doi.org/10.1287/mnsc.34.3.391)

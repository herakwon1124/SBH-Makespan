# SBH-Makespan

A Python implementation of the **classical Shifting Bottleneck
Heuristic (SBH)** for job shop makespan minimization, based on
the algorithms presented in Michael L. Pinedo's
*Scheduling: Theory, Algorithms, and Systems*.

This implementation follows the textbook-based SBH procedure
and uses a custom Branch-and-Bound algorithm to solve
single-machine subproblems.

The code represents a basic implementation of SBH, without
additional precedence constraints for cycle prevention or
extended reoptimization strategies.

It is designed for integration with
[LEKIN](https://github.com/mpinedo170/Lekin_Python).

## Problem formulation

| Problem | Objective |
| --- | --- |
| $J_m \Vert C_{\max}$ | Minimize the overall makespan |
| $1\mid r_j\mid L_{\max}$ | Minimize maximum lateness on a single machine |

Each single-machine subproblem is defined by the release time $r_j$, processing time $p_j$, and artificial due date $d_j$ of each operation.

```math
d_j = C_{\max}(G) - q_j, \qquad L_{\max} = \max_j(C_j-d_j)
```

Here, $G$ is the current precedence graph and $q_j$ is the longest remaining processing time after operation $j$ completes.

## Algorithm

```mermaid
flowchart TD
    A[Build precedence graph] --> B[Update release times, tails and due dates]
    B --> C[Solve unfixed machine subproblems using B&B]
    C --> D[Select bottleneck and check machine arcs]
    D --> E[Reoptimize previously fixed machines]
    E --> F{All machines fixed?}
    F -->|No| B
    F -->|Yes| G[Return schedule]
```

At each iteration, the algorithm selects the unfixed machine with the largest optimal $L_{\max}$:

```math
k^{\ast} = \arg\max_{k\in U} L_{\max}^{\ast}(k)
```

where $U$ is the set of unfixed machines. The selected sequence is added to the precedence graph, and previously fixed machines are reconsidered.

### Branch and Bound

Each single-machine subproblem is solved using a custom Branch-and-Bound algorithm. The initial upper bound is the maximum lateness of an EDD (Earliest Due Date) sequence.

| Bound | Description |
| --- | --- |
| LB1 | Maximum lateness of the fixed prefix |
| LB2 | Maximum lateness based on each remaining operation’s earliest completion, ignoring machine competition |
| LB3 | EDD relaxation, ignoring remaining release times |

```math
LB = \max(LB_1, LB_2, LB_3)
```

Lower bounds are computed at each search node. The upper bound is updated whenever a better complete sequence is found. A node is pruned when $LB\geq UB$.

### Precedence graph and reoptimization

The graph represents job precedence constraints and fixed machine sequences. Release times are computed through a forward pass, and tail times through a backward pass in topological order.

During reoptimization, the machine arcs of a previously fixed machine are temporarily removed and its subproblem is solved again. The new sequence is accepted only if it is acyclic and improves the overall makespan:

```math
C_{\max}(G_{\mathrm{new}}) \lt C_{\max}(G_{\mathrm{old}})
```

Otherwise, including when the candidate has equal makespan or introduces a cycle, the previous sequence is restored. Each previously fixed machine is reconsidered once per SBH iteration.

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

### Running on LEKIN Web

The algorithm can be tested directly on the [LEKIN Scheduling Research Workbench](https://schedulekin.com/) without a local Python installation.

<img width="1424" alt="LEKIN Scheduling Research Workbench" src="https://github.com/user-attachments/assets/a978d9c2-6dbd-442b-b81d-bce2d8dde4db" />

1. Download or copy [`sbh_basic.py`](https://github.com/herakwon1124/SBH-Makespan/blob/main/sbh_basic.py) from this repository.
2. Open [schedulekin.com](https://schedulekin.com/).
3. Select **Custom Python Algorithm** from the **Scheduling Rule** dropdown menu in the bottom-left corner.
4. Create a job shop scheduling problem or import a JSON file from the [`examples/`](examples/) directory.
5. Upload `sbh_basic.py` or paste its source code into the custom algorithm editor.
6. Validate the code and run the algorithm.
7. Inspect the resulting Gantt chart, machine sequences, and makespan.

### Example Instances

Ready-to-use JSON instances are available in the [`examples/`](examples/) directory, including textbook examples from Pinedo's *Scheduling: Theory, Algorithms, and Systems* and standard job shop scheduling benchmarks.

Download and import any of these JSON files into LEKIN Web to test the algorithm.

### Running locally

The algorithm can also be executed using the [lekinpy](https://github.com/mpinedo170/Lekin_Python) library.

```bash
pip install lekinpy
git clone https://github.com/herakwon1124/SBH-Makespan.git
cd SBH-Makespan
```

With a valid LEKIN system object:

```python
from sbh_basic import schedule

result = schedule(system, parameters={"trace": True}, context=None)
```

Set `trace=True` to inspect bottleneck selection, subproblem results, reoptimization, and scheduling progress.

## Scope and limitations

This implementation serves as a textbook-based baseline for
the classical Shifting Bottleneck Heuristic.

### Implementation scope

- One machine per workcenter
- Exact single-machine optimization using Branch and Bound
- One reoptimization pass per SBH iteration
- Strict makespan improvement during reoptimization
- No sequence-dependent setup times

### Cycle handling

The basic implementation does not incorporate additional
precedence constraints or delayed precedence constraints
(DPCs) into the single-machine subproblems to prevent cycles.

Instead, cycles are detected through topological sorting:

- When fixing a new bottleneck introduces a cycle, its
  machine arcs are removed and an error is raised.
- During reoptimization, cyclic candidate sequences are
  rejected and the previous sequence is restored.

### Solution quality

Although each single-machine subproblem is solved exactly
when the search is completed, SBH is a heuristic and does
not guarantee global optimality.

The resulting makespan may differ from those reported in
other SBH implementations due to differences in tie-breaking
rules, subproblem solvers, reoptimization strategies,
and precedence constraint handling.

## References

- Pinedo, M. L. *Scheduling: Theory, Algorithms, and Systems*. Springer. Sections 3.2, 7.1, and 7.2 (single-machine maximum lateness, disjunctive graph representation, and the shifting bottleneck heuristic).
- Adams, J., Balas, E., & Zawack, D. (1988). The shifting bottleneck procedure for job shop scheduling. *Management Science*, 34(3), 391–401. [DOI](https://doi.org/10.1287/mnsc.34.3.391)

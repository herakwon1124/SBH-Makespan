# SBH-Makespan

A Python implementation of the **classical Shifting Bottleneck
Heuristic (SBH)** for job shop makespan minimization, based on
Michael L. Pinedo's *Scheduling: Theory, Algorithms, and Systems*.

The implementation uses a custom Branch-and-Bound algorithm
to solve single-machine subproblems and is designed for
integration with [LEKIN](https://github.com/mpinedo170/Lekin_Python).

It provides a textbook-based baseline for studying, testing,
and comparing job shop scheduling algorithms.

The algorithm can be tested directly on the
[LEKIN Scheduling Research Workbench](https://schedulekin.com/)
without a local Python installation.

## Contents

- [Quick start](#quick-start)
- [Example instances](#example-instances)
- [Computational results](#computational-results)
- [Problem formulation](#problem-formulation)
- [Algorithm](#algorithm)
- [Implementation](#implementation)
- [Scope and limitations](#scope-and-limitations)
- [References](#references)

## Quick start

### Running on LEKIN Web

Before getting started, download the following files:

- Algorithm: [`sbh_basic.py`](sbh_basic.py)
- Example problems: [`examples/`](examples/)

#### Step 1. Open LEKIN Web

Visit [schedulekin.com](https://schedulekin.com/) and click
**Create new problem**.

<img width="1326" alt="LEKIN Scheduling Research Workbench homepage" src="https://github.com/user-attachments/assets/9cad6400-7a1e-4502-9651-d87d749e926f" />

#### Step 2. Set up the problem and import the algorithm

<img width="1373" alt="Problem setup and custom Python algorithm import" src="https://github.com/user-attachments/assets/56f22a66-089b-43fa-b22e-7bf0f3cf61ab" />

1. **Import a problem**

   Click **Import** in the upper-right corner and select a
   `.lekin.json` file from the [`examples/`](examples/) directory.

   Alternatively, create your own scheduling problem using the
   Problem Setup panel.

2. **Select the scheduling rule**

   Select **Custom Python algorithm** from the
   **Scheduling Rule** dropdown menu in the left panel.

3. **Import the algorithm**

   Click **Import .py** in the Algorithm Studio and select
   the downloaded `sbh_basic.py` file.

#### Step 3. Validate and run

1. Adjust the time limit if necessary.
2. Validate the imported Python code.
3. Run the algorithm.

To inspect the detailed Branch-and-Bound search, enter the
following in the **Parameters (JSON Object)** field:

```json
{"trace": true}
```

For larger instances, increasing the time limit may be necessary.
Detailed tracing can be disabled to reduce logging overhead.

#### Step 4. Inspect the results

The resulting schedule can be inspected through:

- Gantt chart
- Machine sequences
- Makespan
- Schedule validation results
- Execution logs

The execution logs report bottleneck selection, makespan
updates, and reoptimization results at each iteration.

### Running locally

The algorithm can also be executed using the
[lekinpy](https://github.com/mpinedo170/Lekin_Python) library.

```bash
pip install lekinpy
git clone https://github.com/herakwon1124/SBH-Makespan.git
cd SBH-Makespan
```

With a valid LEKIN system object:

```python
from sbh_basic import schedule

result = schedule(
    system,
    parameters={"trace": True},
    context=None
)
```

Set `trace=True` to inspect the Branch-and-Bound search
and bound updates, or `trace=False` to disable detailed
search logs.

## Example instances

Ready-to-use LEKIN Lab problem files (`.lekin.json`) are
available in the [`examples/`](examples/) directory.

Download an instance and import it directly into LEKIN Web
without manually entering the problem data.

### Textbook examples

Examples and exercises from Michael L. Pinedo's
*Scheduling: Theory, Algorithms, and Systems*.

| Instance | Jobs | Machines | Operations |
| --- | ---: | ---: | ---: |
| Example 7.2.3 | 4 | 3 | 6 |
| Exercise 7.3 | 3 | 4 | 12 |
| Exercise 7.5 | 3 | 4 | 9 |
| Exercise 7.7 | 11 | 2 | 22 |

Example 7.2.3 can be used to illustrate the cycle-handling
limitations of the basic SBH implementation.

Exercise 7.7 is a two-machine flow shop problem for which
the optimal makespan can be obtained using Johnson's Rule.

### Standard benchmarks

| Instance | Jobs | Machines | Operations |
| --- | ---: | ---: | ---: |
| FT06 | 6 | 6 | 36 |
| LA01–LA05 | 10 | 5 | 50 |
| ABZ5–ABZ6 | 10 | 10 | 100 |

The benchmark instances include:

- Fisher and Thompson benchmarks (FT)
- Lawrence benchmarks (LA)
- Adams, Balas, and Zawack benchmarks (ABZ)

## Computational results

The implementation has been tested on textbook examples
and standard job shop scheduling benchmarks.

The following preliminary results compare the makespan
obtained by SBH with the known optimal makespan.

| Instance | Jobs | Machines | Optimal | SBH | Gap (%) |
| --- | ---: | ---: | ---: | ---: | ---: |
| FT06 | 6 | 6 | 55 | 59 | 7.27 |
| LA01 | 10 | 5 | 666 | 690 | 3.60 |
| LA02 | 10 | 5 | 655 | 684 | 4.43 |
| LA03 | 10 | 5 | 597 | 647 | 8.38 |

The optimality gap is calculated as:

```math
\mathrm{Gap}\ (\%) =
\frac{C_{\max}^{\mathrm{SBH}}-C_{\max}^{\mathrm{opt}}}
{C_{\max}^{\mathrm{opt}}}
\times 100
```

These results are obtained using the basic SBH implementation
described in this repository.

Although the single-machine subproblems are solved exactly
when the search is completed, the overall job shop schedule
is not necessarily optimal.

Different subproblem solvers, tie-breaking rules, and
reoptimization strategies may produce different makespans.

## Problem formulation

| Problem | Objective |
| --- | --- |
| $J_m \Vert C_{\max}$ | Minimize the overall makespan |
| $1\mid r_j\mid L_{\max}$ | Minimize maximum lateness on a single machine |

Each single-machine subproblem is defined by:

| Notation | Description |
| --- | --- |
| $r_j$ | Release time of operation $j$ |
| $p_j$ | Processing time of operation $j$ |
| $d_j$ | Artificial due date of operation $j$ |
| $q_j$ | Longest remaining processing time after operation $j$ completes |
| $C_j$ | Completion time of operation $j$ |
| $G$ | Current precedence graph |
| $C_{\max}(G)$ | Makespan of the current precedence graph |

The artificial due date is defined as:

```math
d_j = C_{\max}(G) - q_j
```

The objective of each single-machine subproblem is to
minimize maximum lateness:

```math
L_{\max} = \max_j(C_j-d_j)
```

## Algorithm

```mermaid
flowchart TD
    A[Build initial precedence graph] --> B[Update release times, tails and due dates]
    B --> C[Solve all unfixed machine subproblems using B&B]
    C --> D[Select machine with largest optimal Lmax]
    D --> E[Add selected machine arcs]
    E --> F{Cycle detected?}
    F -->|Yes| G[Remove new machine arcs and raise error]
    F -->|No| H[Reoptimize previously fixed machines]
    H --> I{All machines fixed?}
    I -->|No| B
    I -->|Yes| J[Return schedule]
```

At each iteration, the algorithm selects the unfixed machine
with the largest optimal $L_{\max}$:

```math
k^{\ast} = \arg\max_{k\in U} L_{\max}^{\ast}(k)
```

where $U$ is the set of unfixed machines.

The selected sequence is added to the precedence graph.
Previously fixed machines are then reoptimized before
proceeding to the next iteration.

### Branch and Bound

Each single-machine subproblem is solved using a custom
Branch-and-Bound algorithm.

The initial upper bound (UB) is obtained by evaluating
an EDD (Earliest Due Date) sequence with release times.

Candidate operations are also explored in EDD order
during branching.

Three lower bounds are used to prune the search tree.

| Bound | Description |
| --- | --- |
| LB1 | Maximum lateness of the fixed prefix |
| LB2 | Maximum lateness based on each remaining operation's earliest completion, ignoring machine competition |
| LB3 | EDD relaxation, ignoring remaining release times |

The combined lower bound is:

```math
LB = \max(LB_1, LB_2, LB_3)
```

Lower bounds are computed at each search node. The upper
bound is updated whenever a better complete sequence is
found.

A node is pruned when:

```math
LB \geq UB
```

When the search is completed without interruption,
the algorithm returns an optimal solution to the
single-machine problem without additional precedence
constraints.

### Precedence graph and reoptimization

The precedence graph represents job precedence constraints
and fixed machine sequences.

- Release times are computed through a forward longest-path pass.
- Tail times are computed through a backward longest-path pass.
- Artificial due dates are updated based on the current
  graph makespan and tail times.
- Topological sorting is used to detect cycles.

During reoptimization, the machine arcs of a previously
fixed machine are temporarily removed. Release times and
artificial due dates are recomputed, and its single-machine
subproblem is solved again.

The candidate sequence is accepted only if it is acyclic
and strictly improves the overall makespan:

```math
C_{\max}(G_{\mathrm{new}}) \lt C_{\max}(G_{\mathrm{old}})
```

Otherwise, including when the candidate has equal makespan
or introduces a cycle, the previous sequence is restored.

Each previously fixed machine is reconsidered once per
SBH iteration, in bottleneck selection order.

## Implementation

The implementation is contained in [`sbh_basic.py`](sbh_basic.py).

| Function | Description |
| --- | --- |
| `solve_lmax_subproblem()` | Solve a single-machine subproblem using Branch and Bound |
| `select_bottleneck()` | Identify the next bottleneck machine |
| `build_precedence_graph()` | Construct the initial precedence graph |
| `recompute_release_times()` | Compute release times through a forward graph pass |
| `recompute_q()` | Compute tail times through a backward graph pass |
| `update_operation_timing()` | Update release times, tails, and artificial due dates |
| `reoptimize_fixed_machines()` | Reoptimize previously fixed machines |
| `run_shifting_bottleneck()` | Execute the SBH procedure |
| `schedule()` | Return a LEKIN-compatible schedule |

## Scope and limitations

This implementation serves as a textbook-based baseline
for the classical Shifting Bottleneck Heuristic.

### Implementation scope

- One machine per workcenter
- Exact single-machine optimization using Branch and Bound
  when the search is completed
- EDD-based initial upper bound and branching order
- One reoptimization pass per SBH iteration
- Strict makespan improvement during reoptimization
- No sequence-dependent setup times

### Cycle handling

Standard job precedence constraints are represented in the
precedence graph throughout the SBH procedure.

However, this basic implementation does not incorporate
additional precedence constraints or delayed precedence
constraints (DPCs) into the single-machine subproblems
to prevent cycles.

Instead, cycles are detected through topological sorting:

- When fixing a new bottleneck introduces a cycle, its
  machine arcs are removed and an error is raised.
- During reoptimization, cyclic candidate sequences are
  rejected and the previous sequence is restored.

Thus, the implementation detects cycles rather than
preventing them during single-machine optimization.

### Computational limitations

The Branch-and-Bound algorithm may require substantial
computation time as the number of operations on a machine
increases.

The overall computational performance depends on both
the problem size and the difficulty of the individual
single-machine subproblems.

A time-limited or interrupted execution does not guarantee
that all single-machine subproblems have been solved
optimally or that the SBH procedure has been completed.

### Solution quality

Although each single-machine subproblem is solved exactly
when the search is completed, SBH does not guarantee a
globally optimal job shop schedule.

Different optimal sequences for a single-machine subproblem
may lead to different overall job shop schedules.

The resulting makespan may therefore differ from those
reported in other SBH implementations due to differences in:

- Single-machine subproblem solvers
- Tie-breaking and bottleneck selection
- Reoptimization strategies and iteration counts
- Acceptance of equal-makespan sequences
- Precedence constraint handling

The purpose of this implementation is to provide a
textbook-based baseline against which extended SBH
implementations can be evaluated.

## References

- Pinedo, M. L. *Scheduling: Theory, Algorithms, and Systems*.
  Springer. Sections 3.2, 7.1, and 7.2 (single-machine maximum
  lateness, disjunctive graph representation, and the shifting
  bottleneck heuristic).

- Adams, J., Balas, E., & Zawack, D. (1988).
  The shifting bottleneck procedure for job shop scheduling.
  *Management Science*, 34(3), 391–401.
  [DOI](https://doi.org/10.1287/mnsc.34.3.391)

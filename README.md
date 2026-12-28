# SBH-Makespan

A Python implementation of the **classical Shifting Bottleneck
Heuristic (SBH)** for job shop makespan minimization, as described
in Michael L. Pinedo's *Scheduling: Theory, Algorithms, and Systems*.

The implementation uses a custom Branch-and-Bound algorithm
to solve precedence-constrained single-machine subproblems
and follows the scheduling algorithm interface of
[LEKIN](https://github.com/mpinedo170/Lekin_Python).

It follows the SBH procedure presented in the textbook, 
with additional precedence handling and cycle fallback for robust execution.

Try the algorithm directly on the
[LEKIN Scheduling Research Workbench](https://schedulekin.com/)
without a local Python installation.

## Contents

I. [Quick start](#i-quick-start)

II. [Example instances](#ii-example-instances)

III. [Computational results](#iii-computational-results)

IV. [Problem formulation](#iv-problem-formulation)

V. [Algorithm](#v-algorithm)

VI. [Implementation](#vi-implementation)

VII. [Scope and limitations](#vii-scope-and-limitations)

VIII. [References](#viii-references)

## I. Quick start

Download the following files:

- Algorithm: [`sbh_basic.py`](sbh_basic.py)
- Example problems: [`examples/`](Examples/)

### Step 1. Open LEKIN Web

Visit [schedulekin.com](https://schedulekin.com/) and click
**Create new problem**.

<img width="1326" alt="LEKIN Scheduling Research Workbench homepage" src="https://github.com/user-attachments/assets/9cad6400-7a1e-4502-9651-d87d749e926f" />

### Step 2. Import the problem and algorithm

<img width="1373" alt="Problem setup and custom Python algorithm import" src="https://github.com/user-attachments/assets/56f22a66-089b-43fa-b22e-7bf0f3cf61ab" />

1. **Import a problem**

   Click **Import** in the upper-right corner and select a
   `.lekin.json` file from [`examples/`](examples/),
   or create your own problem.

2. **Select the scheduling rule**

   Select **Custom Python algorithm** from the
   **Scheduling Rule** dropdown menu in the left panel.

3. **Import the algorithm**

   Click **Import .py** in the Algorithm Studio and select
   `sbh_basic.py`.

### Step 3. Validate and run

1. Adjust the time limit if necessary.
2. Validate the imported Python code.
3. Run the algorithm.

Default execution is silent. To enable detailed
Branch-and-Bound logs, enter the following in the
**Parameters (JSON Object)** field:

```json
{"trace": true}
```

An optional internal optimization deadline can be set with:

```json
{"time_limit_seconds": 10}
```

For larger instances, increase the time limit if necessary
and disable detailed tracing to reduce logging overhead.
The optimization deadline does not include the extra time
needed to build the final schedule.

### Step 4. Inspect the results

Inspect the Gantt chart, machine sequences, makespan,
and schedule validation results.

A completed run is labeled `SBH (Cmax)`.
A time-limited run is labeled `SBH (incomplete)`.
A cycle-fallback run is labeled `SBH (cycle fallback)`.

When `trace` is enabled, the execution logs report
bottleneck selection, makespan updates, and
reoptimization results.

## II. Example instances

Ready-to-use LEKIN problem files (`.lekin.json`) are available
in the [`examples/`](Examples/) directory.

### Textbook examples

| Instance | Jobs | Machines | Operations |
| --- | ---: | ---: | ---: |
| Example 7.2.3 | 4 | 3 | 6 |
| Exercise 7.3 | 3 | 4 | 12 |
| Exercise 7.5 | 3 | 4 | 9 |
| Exercise 7.7 | 11 | 2 | 22 |

### Standard benchmarks

Additional job shop scheduling benchmarks, including FT,
LA, and ABZ instances, are available from
[JSPLIB](https://github.com/tamy0612/JSPLIB).

These instances require conversion to the LEKIN problem
format before import.

## III. Computational results

### Textbook examples

The implementation was tested on selected textbook examples
and exercises.

For examples with verified reference results, the implementation
reproduced the reported makespans.

### Standard benchmarks

The implementation was evaluated on standard job shop
scheduling instances from [JSPLIB](https://github.com/tamy0612/JSPLIB).

| Instance | Jobs | Machines | Operations | Optimal | SBH | Gap (%) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| FT06 | 6 | 6 | 36 | 55 | 59 | 7.27 |
| FT10 | 10 | 10 | 100 | 930 | 1072 | 15.27 |
| FT20 | 20 | 5 | 100 | 1165 | 1275 | 9.44 |
| LA01 | 10 | 5 | 50 | 666 | 690 | 3.60 |
| LA02 | 10 | 5 | 50 | 655 | 684 | 4.43 |
| LA03 | 10 | 5 | 50 | 597 | 647 | 8.38 |
| LA21 | 15 | 10 | 150 | 1046 | 1178 | 12.62 |
| LA36 | 15 | 15 | 225 | 1268 | 1356 | 6.94 |
| ABZ5 | 10 | 10 | 100 | 1234 | 1282 | 3.89 |
| ABZ6 | 10 | 10 | 100 | 943 | 1032 | 9.44 |

The optimality gap is calculated as:

```math
\mathrm{Gap}\ (\%) =
\frac{C_{\max}^{\mathrm{SBH}}-C_{\max}^{\mathrm{opt}}}
{C_{\max}^{\mathrm{opt}}}\times 100
```

## IV. Problem formulation

| Problem | Objective |
| --- | --- |
| $J_m \Vert C_{\max}$ | Minimize overall makespan |
| $1\mid r_j, \mathrm{prec}\mid L_{\max}$ | Minimize single-machine maximum lateness with precedence constraints |

Each single-machine subproblem is defined by:

| Notation | Description |
| --- | --- |
| $r_j$ | Release time |
| $p_j$ | Processing time |
| $d_j$ | Artificial due date |
| $q_j$ | Longest remaining processing time after operation $j$ completes |
| $C_j$ | Completion time |
| $G$ | Current precedence graph |
| $C_{\max}(G)$ | Makespan of the current precedence graph |

Artificial due dates are calculated as:

```math
d_j = C_{\max}(G) - q_j
```

The single-machine objective is:

```math
L_{\max} = \max_j(C_j-d_j)
```

## V. Algorithm

```mermaid
flowchart TD
    A[Build initial precedence graph] --> B[Update release times, tails and due dates]
    B --> C[Solve all unfixed machine subproblems using B&B]
    C --> D[Select bottleneck machine]
    D --> E[Add machine arcs]
    E --> F{Cycle detected?}
    F -->|Yes| G[Remove new arcs, keep earlier sequences, dispatch remaining operations]
    F -->|No| H[Reoptimize previously fixed machines]
    H --> I{All machines fixed?}
    I -->|No| B
    I -->|Yes| J[Return schedule]
    G --> J
```

At each iteration, the unfixed machine with the largest
optimal maximum lateness is selected as the bottleneck:

```math
k^{\ast} = \arg\max_{k\in U} L_{\max}^{\ast}(k)
```

where $U$ is the set of unfixed machines.

### Branch and Bound

Each single-machine subproblem is solved using a custom
Branch-and-Bound algorithm.

A path in the current precedence graph, direct or through
other operations, must be respected when sequencing a
machine. Only operations whose machine predecessors are
already placed may be branched on.

EDD (Earliest Due Date) is used for the initial upper bound
and branching order among precedence-feasible operations.
The initial incumbent is itself required to satisfy those
precedence constraints.

| Bound | Description |
| --- | --- |
| LB1 | Maximum lateness of the fixed prefix |
| LB2 | Earliest completion of each remaining operation, ignoring machine competition |
| LB3 | EDD relaxation, ignoring remaining release times |

```math
LB = \max(LB_1, LB_2, LB_3)
```

A node is pruned when:

```math
LB \geq UB
```

The upper bound is updated whenever a better complete
sequence is found.

The solver guarantees an optimal solution to the
precedence-constrained single-machine subproblem when
the search is completed.

### Precedence graph and reoptimization

The precedence graph represents job precedence constraints
and fixed machine sequences.

- Release times: forward longest-path pass
- Tail times: backward longest-path pass
- Artificial due dates: current graph makespan minus tail times
- Precedence extraction: direct and indirect paths in the current graph
- Cycle detection: topological sorting

During reoptimization, the machine arcs of a previously
fixed machine are removed before precedence constraints
are extracted, and its subproblem is solved again with
updated release times and due dates.

A candidate sequence is accepted only if it is acyclic
and strictly improves the overall makespan:

```math
C_{\max}(G_{\mathrm{new}}) \lt C_{\max}(G_{\mathrm{old}})
```

Otherwise, the previous sequence is restored.

Each previously fixed machine is reconsidered once per
SBH iteration, in bottleneck selection order.

## VI. Implementation

The implementation is contained in [`sbh_basic.py`](sbh_basic.py).

| Function | Description |
| --- | --- |
| `solve_lmax_subproblem()` | Solve precedence-constrained single-machine subproblems |
| `select_bottleneck()` | Identify the next bottleneck |
| `build_precedence_graph()` | Construct the initial precedence graph |
| `recompute_release_times()` | Compute release times |
| `recompute_q()` | Compute tail times |
| `update_operation_timing()` | Update operation timing |
| `reoptimize_fixed_machines()` | Reoptimize previously fixed machines |
| `run_shifting_bottleneck()` | Execute the SBH procedure |
| `ShiftingBottleneckMakespanAlgorithm` | Library algorithm class |
| `schedule()` | Custom-algorithm wrapper around the library class |


### LEKIN integration

#### Library integration (pending)

The implementation follows the `lekinpy` scheduling algorithm
interface. Integration into the official LEKIN library is
currently under review in
[Pull Request #4](https://github.com/mpinedo170/Lekin_Python/pull/4).

Once the integration is available in `lekinpy`, the algorithm
can be used as follows:

```python
from lekinpy.algorithms import ShiftingBottleneckMakespanAlgorithm

algorithm = ShiftingBottleneckMakespanAlgorithm(
    trace=False,
    time_limit_seconds=10,
)

result = algorithm.schedule(system)
```

#### Custom algorithm

In the meantime, the implementation can be used as a custom
Python algorithm through the
[LEKIN Scheduling Research Workbench](https://schedulekin.com/).

The module-level `schedule()` function provides a thin wrapper
for the custom-algorithm interface:

```python
from sbh_basic import schedule

result = schedule(
    system,
    parameters={"trace": True, "time_limit_seconds": 10},
    context=None,
)
```
## VII. Scope and limitations

### Implementation scope

- One machine per workcenter
- Exact single-machine optimization when the search is completed
- Precedence-aware branching for repeated machine visits and indirect graph paths
- EDD-based upper bound and branching order among eligible operations
- One reoptimization pass per SBH iteration
- Strict makespan improvement during reoptimization
- Optional internal time limit for the whole SBH search
- No sequence-dependent setup times
- No delayed precedence constraints (DPCs)

### Cycle handling

Standard job precedence constraints are maintained
throughout the SBH procedure.

The single-machine subproblems now respect precedence
constraints extracted from the current graph, including
repeated visits to the same machine and paths through
other jobs or already-fixed machines. Delayed precedence
constraints (DPCs) are not implemented.

Precedence-aware branching is the primary cycle-prevention
mechanism. Topological sorting remains the final
feasibility check:

- **Bottleneck selection:** if a cycle still occurs, the
  new machine arcs are removed, previously fixed sequences
  are kept, and the remaining operations are dispatched.
- **Reoptimization:** cyclic candidate sequences are rejected
  and the previous sequence is restored.

### Computational performance

Branch-and-Bound computation time may increase substantially
with the number of operations on a machine.

Interrupted executions do not guarantee exact subproblem
solutions or completion of the SBH procedure. When the
search stops early, the algorithm still returns a complete
feasible schedule by dispatching the remaining operations.

### Solution quality

SBH does not guarantee a globally optimal job shop schedule,
even when all single-machine subproblems are solved exactly.

Makespans may differ across implementations due to:

- Subproblem solvers and tie-breaking rules
- Bottleneck selection among tied machines
- Reoptimization strategies and acceptance criteria
- Precedence constraint handling

This implementation provides a textbook-based baseline
for comparison with extended SBH procedures.

## VIII. References

- Pinedo, M. L. *Scheduling: Theory, Algorithms, and Systems*.
  Springer. Sections 3.2, 7.1, and 7.2.

- Adams, J., Balas, E., & Zawack, D. (1988).
  The shifting bottleneck procedure for job shop scheduling.
  *Management Science*, 34(3), 391–401.
  [DOI](https://doi.org/10.1287/mnsc.34.3.391)

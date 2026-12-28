"""Shifting Bottleneck Heuristic for Job Shop Makespan Minimization.

Overall problem: J_m || C_max
Single-machine subproblem: 1 | r_j, prec | L_max

The overall heuristic minimizes job-shop makespan. Each single-machine
subproblem minimizes L_max. Its due date is d_j = Cmax(G) - q_j.
r_j is the forward longest path and q_j is the backward longest path.

1. Solve every open machine and fix the bottleneck machine with the largest optimal L_max.
   An equal L_max keeps the earlier machine name.
2. Add the bottleneck's sequence to the graph.
   Precedence-aware branching is the primary cycle-prevention mechanism.
   Topological sorting remains the final feasibility check.
   If a cycle still occurs, the new arcs are removed, previously fixed
   sequences are kept, and the remaining operations are dispatched.
3. Reoptimize earlier machines. Accept a sequence only when the graph makespan decreases.
   An equal or larger makespan, or a cycle, restores the previous sequence.
4. Repeat until every machine is fixed, then return the LEKIN schedule.

Branch-and-bound solves each subproblem exactly when the search completes.
A path in the current precedence graph, direct or through other operations,
must be respected when sequencing a machine. Delayed precedence constraints
are not implemented. The heuristic is not guaranteed to find a globally
optimal job-shop schedule.

An optional time_limit_seconds deadline covers the whole SBH search.
When the search stops early, a complete feasible schedule is still built
by dispatching. That dispatching time is separate from the optimization limit.
"""

import math
import time
from dataclasses import dataclass, replace

from lekinpy import MachineSchedule, Schedule, ScheduledOperation
from lekinpy.algorithms.base import SchedulingAlgorithm
from lekinpy.exceptions import LekinValidationError

try:
    from lekinpy.exceptions import NotASingleMachineShopError
except ImportError:  # custom-algorithm paste against a wheel without this class
    class NotASingleMachineShopError(LekinValidationError):
        """Raised when SBH is given a workcenter that does not contain exactly one machine."""


COMPLETE_LABEL = "SBH (Cmax)"
INCOMPLETE_LABEL = "SBH (incomplete)"
FALLBACK_LABEL = "SBH (cycle fallback)"


class PrecedenceCycleError(ValueError):
    """Raised when the precedence graph contains a cycle."""


# Operation data

@dataclass(frozen=True)
class OperationData:
    job_id: str
    operation_index: int
    r: float
    p: float
    d: float

    @property
    def name(self):
        return f"{self.job_id}-O{self.operation_index}"

    @property
    def node(self):
        return (self.job_id, self.operation_index)


def normalize_time_limit(time_limit_seconds):
    if time_limit_seconds is None:
        return None
    if isinstance(time_limit_seconds, bool) or not isinstance(time_limit_seconds, (int, float)):
        raise TypeError("time_limit_seconds must be a number or None.")
    value = float(time_limit_seconds)
    if not math.isfinite(value) or value < 0:
        raise ValueError("time_limit_seconds must be a finite nonnegative number.")
    return value


def should_stop(context, deadline=None):
    if deadline is not None and time.monotonic() >= deadline:
        return True
    return (
        context is not None
        and hasattr(context, "should_stop")
        and context.should_stop()
    )


# 1-2. LEKIN input

def build_machine_map(system):
    """Map each workcenter to its single machine and the time that machine is free."""
    machine_by_workcenter = {}
    machine_release_time = {}


    for workcenter in system.workcenters:
        machines = list(workcenter.machines)
        if len(machines) != 1:
            raise NotASingleMachineShopError(
                f"{workcenter.name} must contain exactly one machine."
            )

        machine = machines[0]
        machine_by_workcenter[workcenter.name] = machine
        machine_release_time[workcenter.name] = max(
            0,
            getattr(workcenter, "release", 0),
            getattr(machine, "release", 0),
        )

    return machine_by_workcenter, machine_release_time


def build_machine_subproblems(system, machine_release_time):
    """One 1 | r_j, prec | L_max operation list per workcenter.

    The d stored here is the input job due date.
    Before each solve, update_operation_timing replaces r and d with the graph values.
    """
    operations_by_workcenter = {
        workcenter.name: []
        for workcenter in system.workcenters
    }

    for job in system.jobs:
        job_ready_time = getattr(job, "release", 0)
        due_date = getattr(job, "due", 0)

        for operation_index, operation in enumerate(job.operations):
            workcenter_name = operation.workcenter
            p = operation.processing_time
            r = max(job_ready_time, machine_release_time[workcenter_name])
            operations_by_workcenter[workcenter_name].append(
                OperationData(
                    job_id=job.job_id,
                    operation_index=operation_index,
                    r=r,
                    p=p,
                    d=due_date,
                )
            )
            job_ready_time = r + p

    return operations_by_workcenter


# 3. Single-machine branch and bound

def sequence_lmax(operations, order, machine_ready_time=0):
    current_time = machine_ready_time
    lmax = float("-inf")
    for index in order:
        operation = operations[index]
        current_time = max(current_time, operation.r) + operation.p
        lmax = max(lmax, current_time - operation.d)
    return lmax


# LB2: earliest completion time ignoring competition with other remaining operations
def lb2_earliest_completion(operations, remaining, current_time, current_lmax):
    bound = current_lmax
    for index in remaining:
        operation = operations[index]
        completion = max(current_time, operation.r) + operation.p
        bound = max(bound, completion - operation.d)
    return bound

# LB3: EDD relaxation ignoring release times
def lb3_edd_relaxation(operations, remaining, current_time, current_lmax):
    clock = current_time
    bound = current_lmax
    edd_order = sorted(
        remaining,
        key=lambda index: (
            operations[index].d,
            operations[index].job_id,
            operations[index].operation_index,
        ),
    )
    for index in edd_order:
        operation = operations[index]
        clock += operation.p
        bound = max(bound, clock - operation.d)
    return bound


def edd_key(operation):
    # Earliest due date, then earlier release, shorter p, job id, operation index.
    return (
        operation.d,
        operation.r,
        operation.p,
        operation.job_id,
        operation.operation_index,
    )


def machine_predecessors(graph, operations):
    """Indexes on this machine that must be placed before each operation.

    A path from A to B in the current graph, direct or through other operations,
    means A is a predecessor of B. The machine being solved has no arcs of its own
    in the graph at this point.
    """
    predecessors = {index: set() for index in range(len(operations))}
    if graph is None:
        return predecessors

    index_of = {
        operation.node: index
        for index, operation in enumerate(operations)
    }

    def nodes_reachable_from(start):
        seen = set()
        stack = [start]
        while stack:
            node = stack.pop()
            for edge in graph["next"][node]:
                successor = edge["end"]
                if successor not in seen:
                    seen.add(successor)
                    stack.append(successor)
        return seen

    for index, operation in enumerate(operations):
        for node in nodes_reachable_from(operation.node):
            later = index_of.get(node)
            if later is not None:
                predecessors[later].add(index)
    return predecessors


def ready_indexes(remaining, predecessors):
    return [
        index
        for index in remaining
        if predecessors[index].isdisjoint(remaining)
    ]


def feasible_edd_order(operations, predecessors):
    """EDD among operations whose machine predecessors are already placed."""
    best_order = []
    unplaced = set(range(len(operations)))
    while unplaced:
        ready = ready_indexes(unplaced, predecessors)
        if not ready:
            raise PrecedenceCycleError("No feasible sequence for the machine subproblem.")
        chosen = min(ready, key=lambda index: edd_key(operations[index]))
        best_order.append(chosen)
        unplaced.remove(chosen)
    return tuple(best_order)


def solve_lmax_subproblem(
    operations,
    context=None,
    trace=False,
    machine_ready_time=0,
    graph=None,
    deadline=None,
):
    """Solve 1 | r_j, prec | L_max by branch and bound.

    Use precedence-feasible EDD for the initial upper bound and branching order.
    Prune using LB1, LB2, and LB3. LB2 and LB3 ignore precedence, which keeps
    them valid lower bounds.
    """
    n = len(operations)
    if n == 0:
        return {
            "sequence": (),
            "lmax": float("-inf"),
            "nodes_explored": 0,
            "nodes_pruned": 0,
            "stopped": False,
        }

    predecessors = machine_predecessors(graph, operations)
    best_order = feasible_edd_order(operations, predecessors)
    best_lmax = sequence_lmax(
        operations,
        best_order,
        machine_ready_time=machine_ready_time,
    )

    nodes_explored = 0
    nodes_pruned = 0
    stopped = False

    if trace:
        print()
        print("Initial incumbent (feasible EDD)")
        print("  sequence =", [operations[index].name for index in best_order])
        print("  UB       =", best_lmax)

    def branch_and_bound(prefix, remaining, current_time, current_lmax):
        nonlocal best_order, best_lmax, nodes_explored, nodes_pruned, stopped

        if should_stop(context, deadline):
            stopped = True
            return

        nodes_explored += 1

        if trace:
            print()
            print(f"[Node {nodes_explored}]")
            print("  prefix       =", [operations[index].name for index in prefix])
            print("  remaining    =", [operations[index].name for index in remaining])
            print("  current time =", current_time)
            print("  current Lmax =", current_lmax)
            print("  current UB   =", best_lmax)

        if not remaining:
            if current_lmax < best_lmax:
                best_order = prefix
                best_lmax = current_lmax
                if trace:
                    print("  -> new incumbent")
                    print("     sequence =", [operations[index].name for index in prefix])
                    print("     UB       =", best_lmax)
            return

        # LB1 is the L_max of the operations already placed.
        lb1 = current_lmax
        lb2 = lb2_earliest_completion(operations, remaining, current_time, current_lmax)
        lb3 = lb3_edd_relaxation(operations, remaining, current_time, current_lmax)
        lb = max(lb1, lb2, lb3)

        if trace:
            print(f"  LB1 prefix = {lb1}")
            print(f"  LB2 earliest completion = {lb2}")
            print(f"  LB3 EDD relaxation = {lb3}")
            print("  final LB =", lb)

        if lb >= best_lmax:
            nodes_pruned += 1
            if trace:
                print(f"  -> prune by bound ({lb} >= {best_lmax})")
            return

        candidates = sorted(
            ready_indexes(remaining, predecessors),
            key=lambda index: edd_key(operations[index]),
        )
        for index in candidates:
            operation = operations[index]
            start = max(current_time, operation.r)
            completion = start + operation.p
            lateness = completion - operation.d
            next_lmax = max(current_lmax, lateness)

            if trace:
                print()
                print(f"  try {operation.name}")
                print(f"    r = {operation.r}")
                print(f"    p = {operation.p}")
                print(f"    d = {operation.d}")
                print(f"    S = {start}")
                print(f"    C = {completion}")
                print(f"    L = {lateness}")
                print(f"    new Lmax = {next_lmax}")

            if next_lmax >= best_lmax:
                nodes_pruned += 1
                if trace:
                    print(f"    -> prune immediately ({next_lmax} >= {best_lmax})")
                continue

            branch_and_bound(
                prefix + (index,),
                tuple(candidate for candidate in remaining if candidate != index),
                completion,
                next_lmax,
            )
            if stopped:
                return

    branch_and_bound(
        prefix=(),
        remaining=tuple(range(n)),
        current_time=machine_ready_time,
        current_lmax=float("-inf"),
    )

    return {
        "sequence": tuple(operations[index] for index in best_order),
        "lmax": best_lmax,
        "nodes_explored": nodes_explored,
        "nodes_pruned": nodes_pruned,
        "stopped": stopped,
    }


def solve_machine_subproblems(
    operations_by_workcenter,
    context=None,
    trace=False,
    skip=(),
    graph=None,
    deadline=None,
):
    """Solve every workcenter that still has operations and is not already fixed."""
    results = {}
    for workcenter_name, operations in operations_by_workcenter.items():
        if workcenter_name in skip or not operations:
            continue

        if should_stop(context, deadline):
            results[workcenter_name] = {
                "sequence": (),
                "lmax": float("-inf"),
                "nodes_explored": 0,
                "nodes_pruned": 0,
                "stopped": True,
            }
            break

        if trace:
            print()
            print("#" * 50)
            print(f"SOLVING {workcenter_name}")
            print("#" * 50)

        results[workcenter_name] = solve_lmax_subproblem(
            operations,
            context=context,
            trace=trace,
            graph=graph,
            deadline=deadline,
        )
    return results


# 4. Bottleneck selection

def select_bottleneck(result_by_workcenter):
    if not result_by_workcenter:
        raise ValueError("No machine subproblems were created.")
    return min(
        result_by_workcenter,
        key=lambda name: (-result_by_workcenter[name]["lmax"], name),
    )


def print_iteration_summary(
    operations_by_workcenter,
    result_by_workcenter,
    bottleneck_workcenter,
    machine_by_workcenter,
    title="ITERATION SUMMARY",
    bottleneck_title="BOTTLENECK",
):
    print()
    print("=" * 60)
    print(title)
    print("Overall problem: J_m || C_max")
    print("Machine subproblem: 1 | r_j, prec | L_max")
    print("=" * 60)

    for workcenter_name in sorted(result_by_workcenter):
        print()
        print(f"--- {workcenter_name} ---")
        print("Subproblem:")
        for operation in operations_by_workcenter[workcenter_name]:
            print(
                f"  {operation.name}: "
                f"r={operation.r}, "
                f"p={operation.p}, "
                f"d={operation.d}"
            )

        result = result_by_workcenter[workcenter_name]
        label = "Best" if result["stopped"] else "Optimal"
        print(f"{label} sequence =", [operation.name for operation in result["sequence"]])
        print(f"{label} Lmax =", result["lmax"])
        print("Nodes explored =", result["nodes_explored"])
        print("Nodes pruned =", result["nodes_pruned"])
        print("Optimality proven =", not result["stopped"])

    bottleneck_result = result_by_workcenter[bottleneck_workcenter]
    print()
    print("=" * 60)
    print(bottleneck_title if not any(result["stopped"] for result in result_by_workcenter.values()) else "TENTATIVE " + bottleneck_title)
    print("Workcenter =", bottleneck_workcenter)
    print("Machine =", machine_by_workcenter[bottleneck_workcenter].name)
    label = "Best" if any(result["stopped"] for result in result_by_workcenter.values()) else "Optimal"
    print(f"{label} Lmax =", bottleneck_result["lmax"])
    print("Sequence =", [operation.name for operation in bottleneck_result["sequence"]])
    print("=" * 60)


# 5. Precedence graph

def _new_graph():
    return {
        "operations": {},
        "next": {},
        "indegree": {},
        "edges": [],
        "baseline_release": {},
    }


def add_arc(graph, start, end, arc_type, workcenter_name, weight):
    for edge in graph["next"][start]:
        if (
            edge["end"] == end
            and edge["type"] == arc_type
            and edge["workcenter"] == workcenter_name
        ):
            return

    edge = {
        "start": start,
        "end": end,
        "weight": weight,
        "type": arc_type,
        "workcenter": workcenter_name,
    }
    graph["next"][start].append(edge)
    graph["indegree"][end] += 1
    graph["edges"].append(edge)


def build_precedence_graph(operations_by_workcenter):
    """Operation nodes, plus a job arc between consecutive operations of each job."""
    graph = _new_graph()
    operations_by_job = {}

    for operations in operations_by_workcenter.values():
        for operation in operations:
            node = operation.node
            graph["operations"][node] = operation
            graph["next"][node] = []
            graph["indegree"][node] = 0
            graph["baseline_release"][node] = operation.r
            operations_by_job.setdefault(operation.job_id, []).append(operation)

    for operations in operations_by_job.values():
        ordered = sorted(operations, key=lambda operation: operation.operation_index)
        for first, second in zip(ordered, ordered[1:]):
            add_arc(graph, first.node, second.node, "job", None, first.p)

    return graph


def remove_machine_sequence(graph, workcenter_name):
    """Remove only this workcenter's machine arcs."""
    removed = [
        edge for edge in graph["edges"]
        if edge["type"] == "machine" and edge["workcenter"] == workcenter_name
    ]
    for edge in removed:
        graph["next"][edge["start"]].remove(edge)
        graph["indegree"][edge["end"]] -= 1
        graph["edges"].remove(edge)


def add_machine_sequence(graph, workcenter_name, sequence):
    nodes = [operation.node for operation in sequence]
    for first, second in zip(nodes, nodes[1:]):
        weight = graph["operations"][first].p
        add_arc(graph, first, second, "machine", workcenter_name, weight)


def replace_machine_sequence(graph, workcenter_name, sequence):
    remove_machine_sequence(graph, workcenter_name)
    add_machine_sequence(graph, workcenter_name, sequence)


def topological_order(graph):
    indegree = graph["indegree"].copy()
    ready = []
    order = []

    # Find nodes with no predecessors
    for node in indegree:
        if indegree[node] == 0:
            ready.append(node)

    ready.sort(key=str)

    # Process ready nodes
    while len(ready) > 0:
        node = ready.pop(0)
        order.append(node)

        # Update successor nodes
        for edge in graph["next"][node]:
            successor = edge["end"]
            indegree[successor] -= 1

            if indegree[successor] == 0:
                ready.append(successor)

        ready.sort(key=str)

    # Check for cycles
    if len(order) != len(graph["operations"]):
        raise PrecedenceCycleError("The precedence graph contains a cycle.")

    return order


def recompute_release_times(graph, order=None):
    if order is None:
        order = topological_order(graph)

    release_time = dict(graph["baseline_release"])
    for node in order:
        for edge in graph["next"][node]:
            successor = edge["end"]
            # r_k = max(r_k, r_j + weight(j, k)) over every predecessor j
            release_time[successor] = max(
                release_time[successor],
                release_time[node] + edge["weight"],
            )
    return release_time


# lmax uses the input job due date on the graph node. makespan is Cmax(G).
def graph_objective(graph, release_time=None, with_timing=True):
    if release_time is None:
        release_time = recompute_release_times(graph)

    lmax = float("-inf")
    makespan = 0
    timing = {}
    for node, operation in graph["operations"].items():
        start = release_time[node]
        completion = start + operation.p
        lateness = completion - operation.d
        lmax = max(lmax, lateness)
        makespan = max(makespan, completion)
        if with_timing:
            timing[node] = {
                "operation": operation,
                "start_time": start,
                "completion_time": completion,
                "lateness": lateness,
            }

    return {
        "lmax": lmax,
        "makespan": makespan,
        "release_time": release_time,
        "timing": timing,
    }


# q_j: longest remaining processing time after operation j finishes
def recompute_q(graph, order=None):
    if order is None:
        order = topological_order(graph)

    q = {node: 0 for node in graph["operations"]}
    for node in reversed(order):
        for edge in graph["next"][node]:
            successor = edge["end"]
            remaining = graph["operations"][successor].p + q[successor]
            q[node] = max(q[node], remaining)
    return q


# r_j from the forward longest path; d_j = Cmax(G) - q_j
def update_operation_timing(graph, operations_by_workcenter):
    order = topological_order(graph)
    release_time = recompute_release_times(graph, order)
    q = recompute_q(graph, order)
    cmax = max(
        (release_time[node] + operation.p for node, operation in graph["operations"].items()),
        default=0,
    )
    updated = {}
    for workcenter_name, operations in operations_by_workcenter.items():
        updated[workcenter_name] = [
            replace(
                operation,
                r=release_time[operation.node],
                d=cmax - q[operation.node],
            )
            for operation in operations
        ]
    return updated, cmax


# 6. Reoptimization

def reoptimize_fixed_machines(
    graph,
    operations_by_workcenter,
    sequences,
    selection_order,
    exclude,
    context=None,
    trace=False,
    previous_makespan=None,
    deadline=None,
):
    report = []
    current_makespan = previous_makespan
    if current_makespan is None:
        current_makespan = graph_objective(graph, with_timing=False)["makespan"]

    for workcenter_name in selection_order:
        if workcenter_name == exclude or workcenter_name not in sequences:
            continue

        if should_stop(context, deadline):
            report.append({
                "workcenter": workcenter_name,
                "accepted": False,
                "reason": "stopped",
            })
            break

        previous_sequence = sequences[workcenter_name]
        old_makespan = current_makespan

        # Drop this machine's arcs, then rebuild r_j and artificial d_j from the graph.
        remove_machine_sequence(graph, workcenter_name)
        open_operations, _ = update_operation_timing(graph, operations_by_workcenter)
        result = solve_lmax_subproblem(
            open_operations[workcenter_name],
            context=context,
            trace=trace,
            graph=graph,
            deadline=deadline,
        )

        if result["stopped"] or not result["sequence"]:
            replace_machine_sequence(graph, workcenter_name, previous_sequence)
            report.append({
                "workcenter": workcenter_name,
                "previous_sequence": previous_sequence,
                "candidate_sequence": result["sequence"],
                "previous_makespan": old_makespan,
                "candidate_makespan": None,
                "local_lmax": result["lmax"],
                "accepted": False,
                "reason": "stopped",
            })
            break

        candidate_sequence = result["sequence"]
        replace_machine_sequence(graph, workcenter_name, candidate_sequence)

        # check if the new sequence is feasible(no cycle)
        try:
            candidate_makespan = graph_objective(graph, with_timing=False)["makespan"]
        except PrecedenceCycleError:
            replace_machine_sequence(graph, workcenter_name, previous_sequence)
            report.append({
                "workcenter": workcenter_name,
                "previous_sequence": previous_sequence,
                "candidate_sequence": candidate_sequence,
                "previous_makespan": old_makespan,
                "candidate_makespan": None,
                "local_lmax": result["lmax"],
                "accepted": False,
                "reason": "cycle",
            })
            continue

        # An equal makespan keeps the previous sequence.
        improved = candidate_makespan < old_makespan
        if improved:
            sequences[workcenter_name] = candidate_sequence
            current_makespan = candidate_makespan
            reason = "improved"
        else:
            replace_machine_sequence(graph, workcenter_name, previous_sequence)
            reason = "not improved"

        report.append({
            "workcenter": workcenter_name,
            "previous_sequence": previous_sequence,
            "candidate_sequence": candidate_sequence,
            "previous_makespan": old_makespan,
            "candidate_makespan": candidate_makespan,
            "local_lmax": result["lmax"],
            "accepted": improved,
            "reason": reason,
        })

    return report


# 7. SBH main loop

def run_shifting_bottleneck(
    operations_by_workcenter,
    context=None,
    trace=False,
    deadline=None,
):
    graph = build_precedence_graph(operations_by_workcenter)
    sequences = {}
    selection_order = []
    iterations = []
    current_operations, cmax = update_operation_timing(graph, operations_by_workcenter)
    stopped = False
    fallback = False
    termination_reason = None
    schedulable = [
        workcenter_name
        for workcenter_name, operations in operations_by_workcenter.items()
        if operations
    ]

    while len(sequences) < len(schedulable):
        if should_stop(context, deadline):
            stopped = True
            termination_reason = "time limit or stop request"
            break

        iteration_number = len(iterations) + 1
        results = solve_machine_subproblems(
            current_operations,
            context=context,
            trace=trace,
            skip=sequences,
            graph=graph,
            deadline=deadline,
        )
        if not results:
            break

        search_stopped = any(result["stopped"] for result in results.values())
        if search_stopped and not any(result["sequence"] for result in results.values()):
            stopped = True
            termination_reason = "time limit or stop request"
            break

        bottleneck = select_bottleneck(results)
        bottleneck_result = results[bottleneck]
        iteration = {
            "iteration": iteration_number,
            "operations": current_operations,
            "results": results,
            "bottleneck": bottleneck,
            "sequence": bottleneck_result["sequence"],
            "local_lmax": bottleneck_result["lmax"],
            "reoptimizations": [],
            "makespan_after_fix": None,
            "graph_makespan": None,
            "fixed": False,
            "stopped": search_stopped,
        }

        if search_stopped or not bottleneck_result["sequence"]:
            stopped = True
            termination_reason = "time limit or stop request"
            iterations.append(iteration)
            break

        try:
            replace_machine_sequence(graph, bottleneck, bottleneck_result["sequence"])
            release_after_fix = recompute_release_times(graph)
        except PrecedenceCycleError:
            remove_machine_sequence(graph, bottleneck)
            fallback = True
            stopped = True
            termination_reason = (
                f"{bottleneck} sequence created a cycle after precedence-aware branching."
            )
            iterations.append(iteration)
            break

        sequences[bottleneck] = bottleneck_result["sequence"]
        selection_order.append(bottleneck)
        iteration["fixed"] = True
        fixed_objective = graph_objective(graph, release_after_fix, with_timing=False)
        iteration["makespan_after_fix"] = fixed_objective["makespan"]
        iteration["reoptimizations"] = reoptimize_fixed_machines(
            graph=graph,
            operations_by_workcenter=operations_by_workcenter,
            sequences=sequences,
            selection_order=selection_order,
            exclude=bottleneck,
            context=context,
            trace=trace,
            previous_makespan=fixed_objective["makespan"],
            deadline=deadline,
        )
        if any(item.get("reason") == "stopped" for item in iteration["reoptimizations"]):
            stopped = True
            termination_reason = "time limit or stop request"

        current_operations, cmax = update_operation_timing(graph, operations_by_workcenter)
        iteration["graph_makespan"] = cmax
        iterations.append(iteration)

        if stopped:
            break

    complete = len(sequences) == len(schedulable) and not stopped and not fallback
    if complete:
        termination_reason = "completed"
    elif termination_reason is None:
        termination_reason = "stopped"

    return {
        "graph": graph,
        "sequences": sequences,
        "selection_order": selection_order,
        "iterations": iterations,
        "objective": graph_objective(graph),
        "complete": complete,
        "stopped": stopped,
        "fallback": fallback,
        "termination_reason": termination_reason,
    }


def print_sbh_run(run, machine_by_workcenter):
    for iteration in run["iterations"]:
        if iteration["bottleneck"] not in iteration["results"]:
            continue

        print_iteration_summary(
            operations_by_workcenter=iteration["operations"],
            result_by_workcenter=iteration["results"],
            bottleneck_workcenter=iteration["bottleneck"],
            machine_by_workcenter=machine_by_workcenter,
            title=f"SBH ITERATION {iteration['iteration']}",
            bottleneck_title=f"BOTTLENECK {iteration['iteration']}",
        )

        if not iteration["fixed"]:
            print("Search stopped before this bottleneck was fixed.")
            continue

        print("Makespan after fixing =", iteration["makespan_after_fix"])
        print()
        print(f"REOPTIMIZATION (excluding {iteration['bottleneck']})")
        reoptimizations = iteration["reoptimizations"]
        if not reoptimizations:
            print("  No earlier bottleneck to reoptimize.")
        for item in reoptimizations:
            print()
            print(f"  {item['workcenter']}")
            if item["reason"] == "stopped" and "previous_sequence" not in item:
                print("    stopped before this machine was reoptimized")
                continue
            print("    previous sequence =", [operation.name for operation in item["previous_sequence"]])
            print("    candidate sequence =", [operation.name for operation in item["candidate_sequence"]])
            print("    local Lmax =", item["local_lmax"])
            print("    previous makespan =", item["previous_makespan"])
            print("    candidate makespan =", item["candidate_makespan"])
            if item["accepted"]:
                print("    decision = accept new sequence")
            elif item["reason"] == "cycle":
                print("    decision = keep previous sequence (candidate creates a cycle)")
            elif item["reason"] == "stopped":
                print("    decision = keep previous sequence (search stopped)")
            else:
                print("    decision = keep previous sequence")
        print("Makespan after reoptimization =", iteration["graph_makespan"])

    print()
    print("=" * 60)
    if run["fallback"]:
        print("SBH CYCLE FALLBACK")
    elif run["complete"]:
        print("FINAL SBH SCHEDULE")
    else:
        print("INCOMPLETE SBH RUN")
    print("Overall problem: J_m || C_max")
    print("Termination =", run["termination_reason"])
    print("=" * 60)

    if not run["selection_order"]:
        print("No machine sequence was fixed.")
    else:
        timing = run["objective"]["timing"]
        for workcenter_name in run["selection_order"]:
            sequence = run["sequences"][workcenter_name]
            print()
            print(f"{workcenter_name} ({machine_by_workcenter[workcenter_name].name})")
            print("Sequence =", [operation.name for operation in sequence])
            for operation in sequence:
                slot = timing[operation.node]
                print(
                    f"  {operation.name}: "
                    f"S={slot['start_time']}, "
                    f"C={slot['completion_time']}, "
                    f"L={slot['lateness']}"
                )

    print()
    print("Input due-date Lmax =", run["objective"]["lmax"])
    print("Makespan =" if run["complete"] else "Partial graph makespan =", run["objective"]["makespan"])
    print("All machines fixed =", run["complete"])
    print("=" * 60)


# 8. LEKIN schedule

def build_visualization_schedule(
    system,
    machine_by_workcenter,
    machine_release_time,
    fixed_sequences=None,
    schedule_type=COMPLETE_LABEL,
):
    machine_available = dict(machine_release_time)
    job_available = {
        job.job_id: getattr(job, "release", 0)
        for job in system.jobs
    }
    next_operation_index = {job.job_id: 0 for job in system.jobs}
    scheduled_by_workcenter = {
        workcenter.name: []
        for workcenter in system.workcenters
    }
    fixed_orders = {}
    if fixed_sequences:
        fixed_orders = {
            workcenter_name: [operation.node for operation in sequence]
            for workcenter_name, sequence in fixed_sequences.items()
        }
    fixed_position = {workcenter_name: 0 for workcenter_name in fixed_orders}

    jobs = list(system.jobs)
    total_operations = sum(len(job.operations) for job in jobs)
    number_scheduled = 0

    while number_scheduled < total_operations:
        candidates = []
        for job in jobs:
            operation_index = next_operation_index[job.job_id]
            if operation_index >= len(job.operations):
                continue

            operation = job.operations[operation_index]
            workcenter_name = operation.workcenter
            if workcenter_name in fixed_orders:
                position = fixed_position[workcenter_name]
                order = fixed_orders[workcenter_name]
                if position >= len(order) or order[position] != (job.job_id, operation_index):
                    continue

            earliest_start = max(
                job_available[job.job_id],
                machine_available[workcenter_name],
            )
            candidates.append((
                earliest_start,
                str(job.job_id),
                operation_index,
                job,
                operation,
            ))

        if not candidates:
            raise ValueError("Could not construct a valid LEKIN schedule.")

        start, _, operation_index, job, operation = min(candidates)
        workcenter_name = operation.workcenter
        completion = start + operation.processing_time
        scheduled_operation = ScheduledOperation(
            job_id=job.job_id,
            operation_index=operation_index,
            workcenter=workcenter_name,
            machine=machine_by_workcenter[workcenter_name].name,
            start_time=start,
            end_time=completion,
            sequence_position=len(scheduled_by_workcenter[workcenter_name]),
            status=operation.status,
        )
        scheduled_by_workcenter[workcenter_name].append(scheduled_operation)

        operation.start_time = start
        operation.end_time = completion
        if operation_index == 0:
            job.start_time = start
        job.end_time = completion

        job_available[job.job_id] = completion
        machine_available[workcenter_name] = completion
        next_operation_index[job.job_id] += 1
        if workcenter_name in fixed_position:
            fixed_position[workcenter_name] += 1
        number_scheduled += 1

    all_scheduled = []
    machine_schedules = []
    for workcenter in system.workcenters:
        scheduled_operations = scheduled_by_workcenter[workcenter.name]
        all_scheduled.extend(scheduled_operations)
        machine_schedules.append(
            MachineSchedule(
                workcenter=workcenter.name,
                machine=machine_by_workcenter[workcenter.name].name,
                operations=scheduled_operations,
            )
        )

    makespan = max((operation.end_time for operation in all_scheduled), default=0)
    return Schedule(
        schedule_type=schedule_type,
        time=makespan,
        machines=machine_schedules,
    )


def schedule_label(run):
    if run["fallback"]:
        return FALLBACK_LABEL
    if run["complete"]:
        return COMPLETE_LABEL
    return INCOMPLETE_LABEL


class ShiftingBottleneckMakespanAlgorithm(SchedulingAlgorithm):
    """Shifting Bottleneck Heuristic for job-shop makespan minimization."""

    metadata = {
        "id": "sbh-makespan",
        "display_name": "Shifting Bottleneck Heuristic - Makespan",
        "supports_multi_operation": True,
        "version": "1.0.0",
    }

    def __init__(self, trace=False, time_limit_seconds=None, context=None):
        super().__init__()
        self.trace = bool(trace)
        self.time_limit_seconds = normalize_time_limit(time_limit_seconds)
        self.context = context
        self.last_run = None

    def schedule(self, system):
        self.prepare(system)

        deadline = None
        if self.time_limit_seconds is not None:
            deadline = time.monotonic() + self.time_limit_seconds

        machine_by_workcenter, machine_release_time = build_machine_map(system)
        operations_by_workcenter = build_machine_subproblems(system, machine_release_time)
        run = run_shifting_bottleneck(
            operations_by_workcenter,
            context=self.context,
            trace=self.trace,
            deadline=deadline,
        )
        self.last_run = run
        if self.trace:
            print_sbh_run(run, machine_by_workcenter)
        return build_visualization_schedule(
            system=system,
            machine_by_workcenter=machine_by_workcenter,
            machine_release_time=machine_release_time,
            fixed_sequences=run["sequences"],
            schedule_type=schedule_label(run),
        )


def schedule(system, parameters, context):
    """LEKIN custom-algorithm entry point.

    parameters['trace'] = True prints the branch-and-bound nodes.
    parameters['time_limit_seconds'] sets an internal optimization deadline.
    """
    parameters = parameters or {}
    algorithm = ShiftingBottleneckMakespanAlgorithm(
        trace=bool(parameters.get("trace", False)),
        time_limit_seconds=parameters.get("time_limit_seconds"),
        context=context,
    )
    return algorithm.schedule(system)

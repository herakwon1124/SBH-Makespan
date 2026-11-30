
"""Shifting Bottleneck Heuristic (SBH) for 1 | r_j | L_max.

1. Read the LEKIN input and build r_j, p_j, d_j for every operation.
   - r_j: earliest release time, considering job and machine availability.
   - p_j: processing time from the input.
   - d_j: original job due date.

2. Build one 1 | r_j | L_max subproblem per workcenter.
   - Each workcenter contains one machine.
   - Minimize L_max = max(C_j - d_j) by choosing an operation sequence.

3. Solve each open machine subproblem using exact Branch-and-Bound.
   - Initial UB: useEDD (Earliest Due Date) to obtain a feasible sequence.
     EDD determines the initial solution and branching priority, but is not necessarily optimal when release times are present.

   - LB1 (Prefix):
     LB1 = current_lmax
     The lateness already incurred cannot be reduced.

   - LB2 (Earliest Completion):
     For each remaining operation j:
         C_j = max(current_time, r_j) + p_j
     LB2 = max(current_lmax, max(C_j - d_j))
     Each operation is considered independently, ignoring competition with other remaining operations but respecting its release time.

   - LB3 (EDD Relaxation):
     Schedule all remaining operations in EDD order, ignoring r_j.
     C_j = previous_completion + p_j
     LB3 = max(current_lmax, max(C_j - d_j))
     Removing release-time constraints gives a relaxed problem for which EDD is optimal.

   - Combined LB:
     LB = max(LB1, LB2, LB3)

   - Pruning:
     If LB >= UB, prune the branch.
     If the newly added operation makes current L_max >= UB, prune immediately.

   - When a better complete sequence is found, update UB.
   - Continue until the optimal single-machine L_max is found.
   - No sequence-dependent setup lag is used.

4. Select and fix the bottleneck machine.
   - Choose the unfixed machine with the largest optimal L_max.
   - Break ties using the smaller workcenter name.

5. Update the precedence graph.
   - Job arcs preserve the original operation order within each job.
   - Machine arcs enforce the selected machine sequence.
   - Arc weight = processing time of the predecessor operation.
   - Recompute release times by forward longest-path propagation.
   - Reject sequences that create a cycle.

6. Reoptimize previously fixed bottleneck machines.
   - Temporarily remove the machine's existing sequence arcs.
   - Recompute release times and solve its subproblem again.
   - Evaluate the candidate using the overall graph L_max.
   - Accept only if the graph remains feasible and L_max decreases.
   - Otherwise, restore the previous sequence.

7. Repeat until every machine is fixed.
   - Solve remaining open machines with updated release times.
   - Select the next bottleneck and repeat steps 4-6.

8. Build and return the final LEKIN Schedule.
   - Respect job precedence and fixed machine sequences.
   - Calculate start times, completion times, and makespan.

Key definitions:
    r_j   = Release time
    p_j   = Processing time
    d_j   = Due date
    C_j   = Completion time
    L_j   = C_j - d_j (Lateness)
    L_max = max_j L_j (Maximum lateness)
    UB    = Upper Bound from the best feasible sequence found
    LB    = Lower Bound on the best achievable L_max

Note:
    Branch-and-Bound solves each single-machine subproblem exactly.
    The overall Shifting Bottleneck Heuristic is not guaranteed to produce a globally optimal job-shop schedule.
"""


from dataclasses import dataclass, replace

from lekinpy import MachineSchedule, Schedule, ScheduledOperation


# ============================================================
# Operation stored in a machine subproblem
# ============================================================

@dataclass(frozen=True)
class OperationData:
    job: object
    job_id: str
    operation_index: int
    operation: object
    workcenter_name: str
    r: float
    p: float
    d: float

    @property
    def name(self):
        return f"{self.job_id}-O{self.operation_index}"

    @property
    def node(self):
        return (self.job_id, self.operation_index)


def should_stop(context):
    return (
        context is not None
        and hasattr(context, "should_stop")
        and context.should_stop()
    )


# ============================================================
# 1-2. LEKIN input -> one operation list per workcenter
# ============================================================

def build_machine_map(system):
    """Map each workcenter to its single machine and the time that machine is free."""
    machine_by_workcenter = {}
    machine_release_time = {}


    for workcenter in system.workcenters:
        machines = list(workcenter.machines)
        if len(machines) != 1: # check if each workcenter has exactly one machine
            raise ValueError(f"{workcenter.name} must contain exactly one machine.")

        machine = machines[0]
        machine_by_workcenter[workcenter.name] = machine
        # machine_release_time = max(0, workcenter.release, machine.release)
        machine_release_time[workcenter.name] = max( 
            0,
            getattr(workcenter, "release", 0),
            getattr(machine, "release", 0),
        )

    return machine_by_workcenter, machine_release_time


def build_machine_subproblems(system, machine_release_time):
    """One 1 | r_j | L_max operation list per workcenter.

    p_j: input processing time
    d_j: input due date
    r_j: max(job release time, machine release time)
    the next operation of the same job is ready at r_j + p_j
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
                    job=job,
                    job_id=job.job_id,
                    operation_index=operation_index,
                    operation=operation,
                    workcenter_name=workcenter_name,
                    r=r,
                    p=p,
                    d=due_date,
                )
            )
            job_ready_time = r + p

    return operations_by_workcenter


# ============================================================
# 3. Branch and bound for one machine: 1 | r_j | L_max
# Prune when LB >= UB, and when the operation just added already has Lateness >= UB.
# ============================================================

# LB1: the L_max of the operations already placed.
def schedule_sequence(operations, order, machine_ready_time=0):
    """Schedule one order with no overlap. Returns L_max and one record per operation."""
    current_time = machine_ready_time
    lmax = float("-inf")
    records = []

    for index in order:
        operation = operations[index]
        start = max(current_time, operation.r)  # start time = max(current time, release time)
        completion = start + operation.p        # completion time = start time + processing time
        lateness = completion - operation.d     # lateness = completion time - due date
        lmax = max(lmax, lateness)              # lmax = max(lmax, lateness)
        records.append({
            "operation": operation,
            "start_time": start,                
            "completion_time": completion,       
            "lateness": lateness,                
        })
        current_time = completion                # update current time to completion time

    return lmax, records

# LB2: earliest completion time ignoring competition with other remaining operations
def lb2_earliest_completion(operations, remaining, current_time, current_lmax):
    bound = current_lmax
    for index in remaining:
        operation = operations[index]
        completion = max(current_time, operation.r) + operation.p  # completion time = max(current time, release time) + processing time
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


def solve_lmax_subproblem(
    operations,
    context=None,
    trace=False,
    machine_ready_time=0,
):
    """Solve 1 | r_j | L_max on one machine using branch and bound.

    1. Build an initial feasible sequence in EDD order to make the initial UB

    2. Explore other possible sequences with branch and bound.

    3. At each partial sequence, compute
       LB = max(LB1, LB2, LB3).

    4. Prune the branch when
       - LB >= UB, or
       - the new current L_max is already >= UB.

    5. Whenever a better complete sequence is found, update the best sequence and UB.
    """
    n = len(operations)
    if n == 0:
        return {
            "sequence": (),
            "lmax": float("-inf"),
            "records": [],
            "nodes_explored": 0,
            "nodes_pruned": 0,
            "stopped": False,
        }

    # EDD: earliest due date, then earlier release, shorter p, job id, operation index.
    def edd_key(operation):
        return (
            operation.d,
            operation.r,
            operation.p,
            operation.job_id,
            operation.operation_index,
        )

    best_order = tuple(sorted(range(n), key=lambda index: edd_key(operations[index])))
    best_lmax, _ = schedule_sequence(
        operations,
        best_order,
        machine_ready_time=machine_ready_time,
    )

    nodes_explored = 0
    nodes_pruned = 0
    stopped = False

    if trace:
        print()
        print("Initial incumbent (EDD)")
        print("  sequence =", [operations[index].name for index in best_order])
        print("  UB       =", best_lmax)

    def branch_and_bound(prefix, remaining, current_time, current_lmax):
        nonlocal best_order, best_lmax, nodes_explored, nodes_pruned, stopped

        if should_stop(context):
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
            if current_lmax < best_lmax:  # <: strict improvement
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

        candidates = sorted(remaining, key=lambda index: edd_key(operations[index]))
        for index in candidates:
            operation = operations[index]
            start = max(current_time, operation.r)  # earliest start
            completion = start + operation.p        # completion
            lateness = completion - operation.d     # lateness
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

    best_lmax, best_records = schedule_sequence(
        operations,
        best_order,
        machine_ready_time=machine_ready_time,
    )
    return {
        "sequence": tuple(operations[index] for index in best_order),
        "lmax": best_lmax,
        "records": best_records,
        "nodes_explored": nodes_explored,
        "nodes_pruned": nodes_pruned,
        "stopped": stopped,
    }


def solve_machine_subproblems(operations_by_workcenter, context=None, trace=False, skip=()):
    """Solve every workcenter that still has operations and is not already fixed."""
    results = {}
    for workcenter_name, operations in operations_by_workcenter.items():
        if workcenter_name in skip or not operations:
            continue

        if trace:
            print()
            print("#" * 50)
            print(f"SOLVING {workcenter_name}")
            print("#" * 50)

        results[workcenter_name] = solve_lmax_subproblem(
            operations,
            context=context,
            trace=trace,
        )
    return results


# ============================================================
# 4. Bottleneck: largest optimal L_max.
# ============================================================

def select_bottleneck(result_by_workcenter):
    if not result_by_workcenter:
        raise ValueError("No machine subproblems were created.")
    return min( # select the workcenter with the largest L_max, if equal, the one with the smallest name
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
    print("Machine subproblem: 1 | r_j | L_max")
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
        print("Optimal sequence =", [operation.name for operation in result["sequence"]])
        print("Optimal Lmax =", result["lmax"])
        print("Nodes explored =", result["nodes_explored"])
        print("Nodes pruned =", result["nodes_pruned"])
        print("Optimality proven =", not result["stopped"]) 

    bottleneck_result = result_by_workcenter[bottleneck_workcenter]
    print()
    print("=" * 60)
    print(bottleneck_title)
    print("Workcenter =", bottleneck_workcenter)
    print("Machine =", machine_by_workcenter[bottleneck_workcenter].name)
    print("Optimal Lmax =", bottleneck_result["lmax"])
    print("Sequence =", [operation.name for operation in bottleneck_result["sequence"]])
    print("=" * 60)


# ============================================================
# 5-6. Precedence graph
# Job arcs are added once. Machine arcs are replaced.
# the successor's release time >= predecessor's completion time
# ============================================================

def _new_graph():
    return {
        "operations": {},
        "next": {},
        "indegree": {}, # the number of incoming arcs
        "edges": [],
        "baseline_release": {}, # never overwritten
    }


def add_arc(graph, start, end, arc_type, workcenter_name, weight):
    for edge in graph["next"][start]: # skip if the arc with the same end, type, and workcenter already exists
        if (
            edge["end"] == end
            and edge["type"] == arc_type
            and edge["workcenter"] == workcenter_name
        ):
            return

    edge = {
        "start": start,
        "end": end,
        "weight": weight, # the processing time of the operation
        "type": arc_type,
        "workcenter": workcenter_name,
        "tags": {},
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
    """Remove only this workcenter's machine arcs. Returns how many were removed."""
    removed = [ 
        edge for edge in graph["edges"]
        if edge["type"] == "machine" and edge["workcenter"] == workcenter_name
    ]
    for edge in removed:
        graph["next"][edge["start"]].remove(edge)
        graph["indegree"][edge["end"]] -= 1
        graph["edges"].remove(edge)
    return len(removed)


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
        raise ValueError("The precedence graph contains a cycle.")

    return order


# recompute the release times of the operations
def recompute_release_times(graph):

    release_time = dict(graph["baseline_release"])
    for node in topological_order(graph):
        for edge in graph["next"][node]:
            successor = edge["end"]
            # r_k = max(r_k, r_j + weight(j, k)) over every predecessor j
            release_time[successor] = max( 
                release_time[successor],
                release_time[node] + edge["weight"],
            )
    return release_time


# replace the release times of the operations
def operations_with_release(operations_by_workcenter, release_time):
    updated = {}
    for workcenter_name, operations in operations_by_workcenter.items():
        updated[workcenter_name] = [
            replace(operation, r=release_time[operation.node])
            for operation in operations
        ]
    return updated


# calculate the L_max and makespan when every operation starts at its graph release time
def graph_objective(graph, release_time=None):
    if release_time is None:
        release_time = recompute_release_times(graph)

    lmax = float("-inf")
    makespan = 0
    timing = {}
    for node, operation in graph["operations"].items():
        start = release_time[node]
        completion = start + operation.p # C = r_j + p_j
        lateness = completion - operation.d # L = C - d_j
        lmax = max(lmax, lateness) # L_max = max(L_max, L)
        makespan = max(makespan, completion) # Makespan = max(Makespan, C)
        timing[node] = {
            "operation": operation,
            "start_time": start,
            "completion_time": completion,
            "lateness": lateness,
        }

    if not timing: 
        lmax = float("-inf")

    return {
        "lmax": lmax,
        "makespan": makespan,
        "release_time": release_time,
        "timing": timing,
    }


# ============================================================
# 6. Reoptimize every bottleneck fixed before the one just chosen.
# Keep a candidate only when the graph L_max decreases.
# ============================================================

def reoptimize_fixed_machines(
    graph,
    operations_by_workcenter,
    sequences,
    selection_order, # the order of bottleneck workcenters 
    exclude, # newly fixed bottleneck workcenter
    context=None, # stopping condition
    trace=False, # print the progress
):
    report = []

    for workcenter_name in selection_order:
        if workcenter_name == exclude or workcenter_name not in sequences:
            continue

        if should_stop(context): 
            report.append({
                "workcenter": workcenter_name,
                "accepted": False,
                "reason": "stopped",
            })
            break

        previous_sequence = sequences[workcenter_name]
        previous_objective = graph_objective(graph) 

        # Drop this machine's arcs so the new release times ignore its old sequence.
        remove_machine_sequence(graph, workcenter_name)
        release_time = recompute_release_times(graph)
        open_operations = operations_with_release(operations_by_workcenter, release_time)
        result = solve_lmax_subproblem(
            open_operations[workcenter_name],
            context=context, 
            trace=trace,
        )

        if result["stopped"] or not result["sequence"]: # search stopped or no sequence was returned
            replace_machine_sequence(graph, workcenter_name, previous_sequence) # revert the change
            report.append({
                "workcenter": workcenter_name,
                "previous_sequence": previous_sequence,
                "candidate_sequence": result["sequence"],
                "previous_graph_lmax": previous_objective["lmax"],
                "candidate_graph_lmax": None,
                "local_lmax": result["lmax"],
                "accepted": False,
                "reason": "stopped",
            })
            break

        candidate_sequence = result["sequence"] # candidate sequence from the re-solved local subproblem
        replace_machine_sequence(graph, workcenter_name, candidate_sequence)

        # check if the new sequence is feasible(no cycle)
        try:
            candidate_objective = graph_objective(graph) # includes topological order, if there is a cycle, ValueError is raised
        except ValueError:
            replace_machine_sequence(graph, workcenter_name, previous_sequence) # revert the change
            report.append({
                "workcenter": workcenter_name,
                "previous_sequence": previous_sequence,
                "candidate_sequence": candidate_sequence,
                "previous_graph_lmax": previous_objective["lmax"],
                "candidate_graph_lmax": None,
                "local_lmax": result["lmax"],
                "accepted": False,
                "reason": "cycle",
            })
            continue

        # An equal graph L_max keeps the previous sequence.
        improved = candidate_objective["lmax"] < previous_objective["lmax"]
        if improved:
            sequences[workcenter_name] = candidate_sequence
            reason = "improved"
        else:
            replace_machine_sequence(graph, workcenter_name, previous_sequence)
            reason = "not improved"

        report.append({
            "workcenter": workcenter_name,
            "previous_sequence": previous_sequence,
            "candidate_sequence": candidate_sequence,
            "previous_graph_lmax": previous_objective["lmax"],
            "candidate_graph_lmax": candidate_objective["lmax"],
            "local_lmax": result["lmax"],
            "accepted": improved,
            "reason": reason,
        })

    return report


# ============================================================
# 7. Main loop: solve, fix the bottleneck, reoptimize, update r_j
# ============================================================

def run_shifting_bottleneck(operations_by_workcenter, context=None, trace=False):
    graph = build_precedence_graph(operations_by_workcenter) 
    sequences = {} # the sequence of the operations for each workcenter
    selection_order = [] # the order of bottleneck workcenters 
    iterations = []
    current_operations = operations_by_workcenter
    stopped = False
    schedulable = [
        workcenter_name
        for workcenter_name, operations in operations_by_workcenter.items()
        if operations
    ]

    while len(sequences) < len(schedulable):
        if should_stop(context):
            stopped = True
            break

        iteration_number = len(iterations) + 1
        results = solve_machine_subproblems(
            current_operations,
            context=context,
            trace=trace,
            skip=sequences, # the sequences of the already fixed workcenters
        )
        if not results:
            break

        search_stopped = any(result["stopped"] for result in results.values())
        bottleneck = select_bottleneck(results)
        bottleneck_result = results[bottleneck]
        iteration = {
            "iteration": iteration_number,
            "operations": current_operations,
            "results": results,
            "bottleneck": bottleneck,
            "sequence": bottleneck_result["sequence"],
            "local_lmax": bottleneck_result["lmax"], # the L_max of the subproblem
            "reoptimizations": [],
            "graph_lmax_after_fix": None, # the L_max of the graph after fixing the bottleneck workcenter
            "graph_lmax": None, # the L_max of the graph after reoptimizing 
            "fixed": False,
            "stopped": search_stopped,
        }

        if search_stopped or not bottleneck_result["sequence"]:
            stopped = True
            iterations.append(iteration)
            break

        try:
            replace_machine_sequence(graph, bottleneck, bottleneck_result["sequence"])
            recompute_release_times(graph)  # raises when the new arcs create a cycle
        except ValueError as error:
            remove_machine_sequence(graph, bottleneck)
            raise ValueError(
                f"{bottleneck} sequence conflicts with job precedence."
            ) from error

        sequences[bottleneck] = bottleneck_result["sequence"]
        selection_order.append(bottleneck)
        iteration["fixed"] = True
        iteration["graph_lmax_after_fix"] = graph_objective(graph)["lmax"] # the L_max of the graph after fixing the bottleneck workcenter
        iteration["reoptimizations"] = reoptimize_fixed_machines(
            graph=graph,
            operations_by_workcenter=operations_by_workcenter,
            sequences=sequences,
            selection_order=selection_order,
            exclude=bottleneck,
            context=context,
            trace=trace,
        )
        if any(item.get("reason") == "stopped" for item in iteration["reoptimizations"]):
            stopped = True

        release_time = recompute_release_times(graph) # r_k = max(r_k, r_j + weight(j, k))
        current_operations = operations_with_release(operations_by_workcenter, release_time)
        iteration["graph_lmax"] = graph_objective(graph, release_time)["lmax"]
        iterations.append(iteration)

        if stopped:
            break

    return {
        "graph": graph,
        "sequences": sequences,
        "selection_order": selection_order,
        "iterations": iterations,
        "objective": graph_objective(graph),
        "complete": len(sequences) == len(schedulable) and not stopped,
        "stopped": stopped,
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

        print("Graph Lmax after fixing =", iteration["graph_lmax_after_fix"])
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
            print("    previous graph Lmax =", item["previous_graph_lmax"])
            print("    candidate graph Lmax =", item["candidate_graph_lmax"])
            if item["accepted"]:
                print("    decision = accept new sequence")
            elif item["reason"] == "cycle":
                print("    decision = keep previous sequence (candidate creates a cycle)")
            elif item["reason"] == "stopped":
                print("    decision = keep previous sequence (search stopped)")
            else:
                print("    decision = keep previous sequence")
        print("Graph Lmax after reoptimization =", iteration["graph_lmax"])

    print()
    print("=" * 60)
    print("FINAL SBH SCHEDULE")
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
    print("Graph Lmax =", run["objective"]["lmax"])
    print("Makespan =", run["objective"]["makespan"])
    print("All machines fixed =", run["complete"])
    print("=" * 60)


# ============================================================
# 8. LEKIN schedule.
# ============================================================

def build_visualization_schedule(
    system,
    machine_by_workcenter,
    machine_release_time,
    fixed_sequences=None,
    schedule_type="SBH 1|r_j|Lmax",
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


def schedule(system, parameters, context):
    """LEKIN entry point. parameters['trace'] = True prints the branch-and-bound nodes."""
    parameters = parameters or {}
    trace = bool(parameters.get("trace", False))

    if hasattr(system, "validate"):
        system.validate()

    machine_by_workcenter, machine_release_time = build_machine_map(system)
    operations_by_workcenter = build_machine_subproblems(system, machine_release_time)
    run = run_shifting_bottleneck(
        operations_by_workcenter,
        context=context,
        trace=trace,
    )
    print_sbh_run(run, machine_by_workcenter)
    return build_visualization_schedule(
        system=system,
        machine_by_workcenter=machine_by_workcenter,
        machine_release_time=machine_release_time,
        fixed_sequences=run["sequences"],
        schedule_type="SBH 1|r_j|Lmax",
    )
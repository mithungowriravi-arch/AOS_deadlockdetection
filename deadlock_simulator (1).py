"""
Deadlock Detection and Recovery Simulator using Wait-For Graph (WFG)
======================================================================
Implements:
  - Wait-For Graph construction from process-resource allocation state
  - DFS-based cycle detection (lightweight, online)
  - Tarjan's SCC algorithm (precise deadlock group identification)
  - Three recovery strategies:
      1. Process Abort (terminate cheapest victim)
      2. Resource Preemption with Rollback
      3. Severity-Aware Victim Selection (weighted cost function)
  - Performance metrics: detection time, recovery cost, throughput

Run:
    python deadlock_simulator.py
"""

import sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace") if hasattr(sys.stdout, "reconfigure") else None

import time
import random
import copy
from collections import defaultdict, deque
from typing import Dict, List, Set, Tuple, Optional


# -----------------------------------------------------------------------------
# DATA STRUCTURES
# -----------------------------------------------------------------------------

class Process:
    def __init__(self, pid: str, priority: int = 1,
                 remaining_time: float = 10.0, resources_held: List[str] = None):
        self.pid = pid
        self.priority = priority                   # higher = more important
        self.remaining_time = remaining_time       # simulated CPU time left
        self.resources_held: List[str] = resources_held or []
        self.waiting_for: Optional[str] = None     # resource it is blocked on
        self.state = "RUNNING"                     # RUNNING | WAITING | TERMINATED

    def severity_score(self) -> float:
        """
        Weighted cost function used by severity-aware victim selection.
        Lower score = cheaper to abort.
        Score = (resources_held * 3) + (remaining_time * 0.5) + (priority * 2)
        """
        return (len(self.resources_held) * 3.0 +
                self.remaining_time * 0.5 +
                self.priority * 2.0)

    def __repr__(self):
        return (f"Process({self.pid}, pri={self.priority}, "
                f"rem={self.remaining_time:.1f}s, held={self.resources_held}, "
                f"waiting={self.waiting_for})")


class Resource:
    def __init__(self, rid: str, total: int = 1):
        self.rid = rid
        self.total = total
        self.available = total
        self.held_by: List[str] = []       # list of PIDs holding this resource

    def __repr__(self):
        return f"Resource({self.rid}, avail={self.available}/{self.total}, held_by={self.held_by})"


class PerformanceMetrics:
    def __init__(self):
        self.detection_times: List[float] = []
        self.recovery_costs: List[int] = []        # number of processes aborted
        self.throughput_before: int = 0
        self.throughput_after: int = 0
        self.total_deadlocks_detected: int = 0
        self.total_recoveries: int = 0

    def record_detection(self, elapsed: float):
        self.detection_times.append(elapsed)
        self.total_deadlocks_detected += 1

    def record_recovery(self, aborted: int):
        self.recovery_costs.append(aborted)
        self.total_recoveries += 1

    def avg_detection_time(self) -> float:
        return sum(self.detection_times) / len(self.detection_times) if self.detection_times else 0.0

    def avg_recovery_cost(self) -> float:
        return sum(self.recovery_costs) / len(self.recovery_costs) if self.recovery_costs else 0.0

    def report(self):
        print("\n" + "=" * 55)
        print("        [STATS]  PERFORMANCE METRICS REPORT")
        print("=" * 55)
        print(f"  Total deadlocks detected   : {self.total_deadlocks_detected}")
        print(f"  Total recoveries performed : {self.total_recoveries}")
        print(f"  Avg detection time (ms)    : {self.avg_detection_time()*1000:.3f}")
        print(f"  Avg recovery cost (aborts) : {self.avg_recovery_cost():.2f}")
        print(f"  Throughput (before)        : {self.throughput_before} processes")
        print(f"  Throughput (after)         : {self.throughput_after} processes")
        print("=" * 55)


# -----------------------------------------------------------------------------
# WAIT-FOR GRAPH
# -----------------------------------------------------------------------------

class WaitForGraph:
    """
    Directed graph where edge Pi -> Pj means:
    Pi is waiting for a resource currently held by Pj.
    """

    def __init__(self):
        # adjacency list: pid -> set of pids it is waiting on
        self.adj: Dict[str, Set[str]] = defaultdict(set)
        self.vertices: Set[str] = set()

    def clear(self):
        self.adj.clear()
        self.vertices.clear()

    def add_edge(self, from_pid: str, to_pid: str):
        self.vertices.add(from_pid)
        self.vertices.add(to_pid)
        self.adj[from_pid].add(to_pid)

    def remove_vertex(self, pid: str):
        """Remove a process node and all its edges (used during recovery)."""
        self.vertices.discard(pid)
        self.adj.pop(pid, None)
        for neighbors in self.adj.values():
            neighbors.discard(pid)

    def build_from_state(self, processes: Dict[str, Process],
                         resources: Dict[str, Resource]):
        """
        Reconstruct the WFG from current allocation state.
        For each waiting process Pi blocked on resource R,
        add edge Pi -> Pj for every Pj currently holding R.
        """
        self.clear()
        for pid, proc in processes.items():
            if proc.state == "WAITING" and proc.waiting_for:
                res = resources.get(proc.waiting_for)
                if res:
                    for holder_pid in res.held_by:
                        if holder_pid != pid:
                            self.add_edge(pid, holder_pid)

    def display(self, processes: Dict[str, Process]):
        print("\n  +- Wait-For Graph (WFG) ------------------+")
        if not self.vertices:
            print("  |  (empty — no waiting processes)         |")
        else:
            for pid in sorted(self.vertices):
                neighbors = sorted(self.adj.get(pid, set()))
                state = processes[pid].state if pid in processes else "?"
                if neighbors:
                    arrows = " -> ".join(neighbors)
                    print(f"  |  {pid} [{state}]  --->  {arrows}")
                else:
                    print(f"  |  {pid} [{state}]  (no outgoing edges)")
        print("  +-----------------------------------------+")

    # -- DFS-BASED CYCLE DETECTION --------------------------------------------

    def dfs_has_cycle(self) -> Tuple[bool, List[str]]:
        """
        Returns (cycle_found, cycle_path).
        Uses iterative DFS with a recursion stack to detect back edges.
        O(V + E) time.
        """
        visited: Set[str] = set()
        rec_stack: Set[str] = set()
        parent: Dict[str, Optional[str]] = {}

        def dfs(start: str) -> Optional[List[str]]:
            stack = [(start, iter(sorted(self.adj.get(start, set()))))]
            path = [start]
            visited.add(start)
            rec_stack.add(start)

            while stack:
                node, children = stack[-1]
                try:
                    child = next(children)
                    if child not in visited:
                        visited.add(child)
                        rec_stack.add(child)
                        parent[child] = node
                        path.append(child)
                        stack.append((child, iter(sorted(self.adj.get(child, set())))))
                    elif child in rec_stack:
                        # Back edge found -> cycle
                        idx = path.index(child)
                        return path[idx:]
                except StopIteration:
                    stack.pop()
                    rec_stack.discard(node)
                    if path and path[-1] == node:
                        path.pop()
            return None

        for v in sorted(self.vertices):
            if v not in visited:
                cycle = dfs(v)
                if cycle:
                    return True, cycle
        return False, []

    # -- TARJAN'S SCC ---------------------------------------------------------

    def tarjan_scc(self) -> List[List[str]]:
        """
        Tarjan's strongly connected components algorithm.
        SCCs with size > 1 represent deadlocked process groups.
        Returns list of deadlocked groups (each group is a list of PIDs).
        O(V + E) time.
        """
        index_counter = [0]
        stack: List[str] = []
        lowlink: Dict[str, int] = {}
        index: Dict[str, int] = {}
        on_stack: Set[str] = set()
        sccs: List[List[str]] = []

        def strongconnect(v: str):
            index[v] = index_counter[0]
            lowlink[v] = index_counter[0]
            index_counter[0] += 1
            stack.append(v)
            on_stack.add(v)

            for w in sorted(self.adj.get(v, set())):
                if w not in index:
                    strongconnect(w)
                    lowlink[v] = min(lowlink[v], lowlink[w])
                elif w in on_stack:
                    lowlink[v] = min(lowlink[v], index[w])

            if lowlink[v] == index[v]:
                scc = []
                while True:
                    w = stack.pop()
                    on_stack.discard(w)
                    scc.append(w)
                    if w == v:
                        break
                if len(scc) > 1:   # only multi-process SCCs are deadlocks
                    sccs.append(scc)

        for v in sorted(self.vertices):
            if v not in index:
                strongconnect(v)

        return sccs


# -----------------------------------------------------------------------------
# RECOVERY ENGINE
# -----------------------------------------------------------------------------

class RecoveryEngine:

    def __init__(self, processes: Dict[str, Process],
                 resources: Dict[str, Resource],
                 metrics: PerformanceMetrics):
        self.processes = processes
        self.resources = resources
        self.metrics = metrics

    def _release_resources(self, pid: str):
        """Release all resources held by a process and make them available."""
        proc = self.processes[pid]
        for rid in list(proc.resources_held):
            res = self.resources.get(rid)
            if res and pid in res.held_by:
                res.held_by.remove(pid)
                res.available += 1
                print(f"      -> Resource {rid} released (now {res.available}/{res.total} available)")
        proc.resources_held.clear()
        proc.waiting_for = None
        proc.state = "TERMINATED"

    def _unblock_waiters(self):
        """After releasing resources, unblock any processes now able to proceed."""
        unblocked = []
        for pid, proc in self.processes.items():
            if proc.state == "WAITING" and proc.waiting_for:
                res = self.resources.get(proc.waiting_for)
                if res and res.available > 0:
                    res.available -= 1
                    res.held_by.append(pid)
                    proc.resources_held.append(proc.waiting_for)
                    proc.waiting_for = None
                    proc.state = "RUNNING"
                    unblocked.append(pid)
        if unblocked:
            print(f"      -> Unblocked processes: {', '.join(unblocked)}")
        return unblocked

    # -- STRATEGY 1: PROCESS ABORT --------------------------------------------

    def strategy_process_abort(self, deadlocked: List[str]):
        """
        Terminate all processes in the deadlocked group one by one
        (cheapest first by resource count) until the cycle is broken.
        """
        print("\n  [R] STRATEGY: Process Abort")
        aborted = 0
        # Sort by fewest resources held first (cheapest to abort)
        victims = sorted(deadlocked,
                         key=lambda p: len(self.processes[p].resources_held))
        for pid in victims:
            if pid not in self.processes or self.processes[pid].state == "TERMINATED":
                continue
            print(f"    [CUT]  Aborting {pid} ...")
            self._release_resources(pid)
            aborted += 1
            # Check if deadlock is resolved after each abort
            wfg = WaitForGraph()
            wfg.build_from_state(self.processes, self.resources)
            has_cycle, _ = wfg.dfs_has_cycle()
            if not has_cycle:
                print(f"    [DONE]  Deadlock resolved after aborting {aborted} process(es).")
                break
        self._unblock_waiters()
        self.metrics.record_recovery(aborted)
        return aborted

    # -- STRATEGY 2: RESOURCE PREEMPTION WITH ROLLBACK -----------------------

    def strategy_preemption_rollback(self, deadlocked: List[str]):
        """
        Preempt resources from the process holding the most resources
        and simulate a rollback (reset remaining_time to original estimate).
        """
        print("\n  [Y] STRATEGY: Resource Preemption with Rollback")
        aborted = 0
        # Pick the process holding the most resources as preemption target
        victim_pid = max(deadlocked,
                         key=lambda p: len(self.processes[p].resources_held))
        proc = self.processes[victim_pid]
        print(f"    [CUT]  Preempting resources from {victim_pid} (held: {proc.resources_held})")
        print(f"    [BACK]  Simulating rollback: remaining_time reset from {proc.remaining_time:.1f}s -> {proc.remaining_time + 5.0:.1f}s")
        proc.remaining_time += 5.0   # rollback penalty
        self._release_resources(victim_pid)
        proc.state = "WAITING"       # process is rolled back, not terminated
        aborted += 1
        self._unblock_waiters()
        print(f"    [DONE]  Preemption complete. {victim_pid} rolled back and re-queued.")
        self.metrics.record_recovery(aborted)
        return aborted

    # -- STRATEGY 3: SEVERITY-AWARE VICTIM SELECTION -------------------------

    def strategy_severity_aware(self, deadlocked: List[str]):
        """
        Select victim using weighted cost function:
          score = (resources_held × 3) + (remaining_time × 0.5) + (priority × 2)
        Lowest score = cheapest to terminate.
        """
        print("\n  [G] STRATEGY: Severity-Aware Victim Selection")
        scores = {pid: self.processes[pid].severity_score()
                  for pid in deadlocked
                  if self.processes[pid].state != "TERMINATED"}
        if not scores:
            print("    [!]  No eligible victims found.")
            return 0

        print("    [LIST] Severity Scores:")
        for pid, score in sorted(scores.items(), key=lambda x: x[1]):
            p = self.processes[pid]
            print(f"       {pid}: score={score:.2f}  "
                  f"[held={len(p.resources_held)}, rem={p.remaining_time:.1f}s, pri={p.priority}]")

        victim_pid = min(scores, key=scores.get)
        print(f"    [TARGET] Selected victim: {victim_pid} (score={scores[victim_pid]:.2f})")
        self._release_resources(victim_pid)
        self._unblock_waiters()
        print(f"    [DONE]  {victim_pid} terminated. Deadlock recovery complete.")
        self.metrics.record_recovery(1)
        return 1


# -----------------------------------------------------------------------------
# SIMULATOR CORE
# -----------------------------------------------------------------------------

class DeadlockSimulator:

    def __init__(self):
        self.processes: Dict[str, Process] = {}
        self.resources: Dict[str, Resource] = {}
        self.wfg = WaitForGraph()
        self.metrics = PerformanceMetrics()
        self.completed_processes: int = 0

    def add_process(self, pid: str, priority: int = 1, remaining_time: float = 10.0):
        self.processes[pid] = Process(pid, priority, remaining_time)

    def add_resource(self, rid: str, total: int = 1):
        self.resources[rid] = Resource(rid, total)

    def allocate(self, pid: str, rid: str) -> bool:
        """Allocate resource rid to process pid. Returns False if unavailable."""
        proc = self.processes.get(pid)
        res = self.resources.get(rid)
        if not proc or not res:
            print(f"  [!]  Unknown process '{pid}' or resource '{rid}'")
            return False
        if res.available > 0:
            res.available -= 1
            res.held_by.append(pid)
            proc.resources_held.append(rid)
            print(f"  [OK]  {pid} acquired {rid} (available: {res.available}/{res.total})")
            return True
        else:
            proc.state = "WAITING"
            proc.waiting_for = rid
            print(f"  [WAIT] {pid} is WAITING for {rid} (held by: {res.held_by})")
            return False

    def release(self, pid: str, rid: str):
        """Release resource rid from process pid."""
        proc = self.processes.get(pid)
        res = self.resources.get(rid)
        if proc and res and rid in proc.resources_held:
            proc.resources_held.remove(rid)
            res.held_by.remove(pid)
            res.available += 1
            print(f"  [FREE] {pid} released {rid}")

    def detect_deadlock(self, algorithm: str = "tarjan") -> Tuple[bool, List[List[str]]]:
        """
        Build WFG and run chosen detection algorithm.
        algorithm: 'dfs' | 'tarjan'
        Returns (deadlock_found, list_of_deadlocked_groups)
        """
        t0 = time.perf_counter()
        self.wfg.build_from_state(self.processes, self.resources)

        if algorithm == "dfs":
            has_cycle, cycle_path = self.wfg.dfs_has_cycle()
            elapsed = time.perf_counter() - t0
            if has_cycle:
                self.metrics.record_detection(elapsed)
                return True, [cycle_path]
            return False, []
        else:  # tarjan
            sccs = self.wfg.tarjan_scc()
            elapsed = time.perf_counter() - t0
            if sccs:
                self.metrics.record_detection(elapsed)
                return True, sccs
            return False, []

    def recover(self, deadlocked_groups: List[List[str]], strategy: str = "severity"):
        """
        Apply recovery strategy to all deadlocked groups.
        strategy: 'abort' | 'preemption' | 'severity'
        """
        engine = RecoveryEngine(self.processes, self.resources, self.metrics)
        for group in deadlocked_groups:
            print(f"\n  [LOCK] Deadlocked group: {group}")
            if strategy == "abort":
                engine.strategy_process_abort(group)
            elif strategy == "preemption":
                engine.strategy_preemption_rollback(group)
            else:
                engine.strategy_severity_aware(group)

    def system_status(self):
        """Print current system state."""
        print("\n  +- System State ----------------------------------+")
        for pid, proc in sorted(self.processes.items()):
            if proc.state != "TERMINATED":
                wait = f"waiting for {proc.waiting_for}" if proc.waiting_for else "running"
                print(f"  |  {pid}: [{proc.state}] held={proc.resources_held} | {wait}")
        print("  |")
        for rid, res in sorted(self.resources.items()):
            print(f"  |  {rid}: {res.available}/{res.total} available | held by {res.held_by}")
        print("  +---------------------------------------------------+")


# -----------------------------------------------------------------------------
# INTERACTIVE MENU
# -----------------------------------------------------------------------------

def banner():
    print("""
+======================================================+
|   DEADLOCK DETECTION & RECOVERY SIMULATOR            |
|   Using Wait-For Graph (WFG)                         |
|   Algorithms: DFS Cycle Detection + Tarjan's SCC     |
+======================================================+
""")

def print_menu():
    print("""
  +- MENU -------------------------------------------+
  |  1. Add process                                  |
  |  2. Add resource                                 |
  |  3. Allocate resource to process                 |
  |  4. Release resource from process                |
  |  5. Show system status                           |
  |  6. Show Wait-For Graph                          |
  |  7. Detect deadlock (DFS)                        |
  |  8. Detect deadlock (Tarjan SCC)                 |
  |  9. Detect + Auto-Recover (choose strategy)      |
  |  10. Run built-in DEMO scenario                  |
  |  11. Performance metrics                         |
  |  0. Exit                                         |
  +--------------------------------------------------+""")

def choose_strategy() -> str:
    print("""
  Recovery strategies:
    1. Process Abort          (terminate cheapest first)
    2. Resource Preemption    (preempt + rollback)
    3. Severity-Aware         (weighted cost function) [default]
""")
    ch = input("  Select strategy [1/2/3]: ").strip()
    return {"1": "abort", "2": "preemption", "3": "severity"}.get(ch, "severity")

def run_demo(sim: DeadlockSimulator):
    """
    Classic 3-process circular deadlock:
      P1 holds R1, waits for R2
      P2 holds R2, waits for R3
      P3 holds R3, waits for R1
    """
    print("\n" + "-" * 55)
    print("  [DEMO] DEMO: Classic 3-process circular deadlock")
    print("-" * 55)

    # Fresh simulator for demo
    sim.processes.clear()
    sim.resources.clear()

    sim.add_process("P1", priority=3, remaining_time=8.0)
    sim.add_process("P2", priority=1, remaining_time=15.0)
    sim.add_process("P3", priority=2, remaining_time=5.0)

    sim.add_resource("R1", total=1)
    sim.add_resource("R2", total=1)
    sim.add_resource("R3", total=1)

    print("\n  [PKG] Phase 1: Initial allocations")
    sim.allocate("P1", "R1")
    sim.allocate("P2", "R2")
    sim.allocate("P3", "R3")

    print("\n  [PKG] Phase 2: Creating circular wait")
    sim.allocate("P1", "R2")   # P1 waits for R2 (held by P2)
    sim.allocate("P2", "R3")   # P2 waits for R3 (held by P3)
    sim.allocate("P3", "R1")   # P3 waits for R1 (held by P1)

    sim.system_status()

    print("\n  [SCAN] Building Wait-For Graph ...")
    sim.wfg.build_from_state(sim.processes, sim.resources)
    sim.wfg.display(sim.processes)

    print("\n  [SCAN] Running DFS Cycle Detection ...")
    found, groups = sim.detect_deadlock("dfs")
    if found:
        print(f"  [!]  DEADLOCK DETECTED via DFS! Cycle: {groups[0]}")
    
    print("\n  [SCAN] Running Tarjan SCC ...")
    found2, groups2 = sim.detect_deadlock("tarjan")
    if found2:
        for g in groups2:
            print(f"  [!]  DEADLOCK GROUP (Tarjan SCC): {g}")

    print("\n  [FIX]  Applying Severity-Aware Recovery ...")
    sim.recover(groups2, strategy="severity")

    sim.system_status()
    sim.wfg.build_from_state(sim.processes, sim.resources)
    sim.wfg.display(sim.processes)

    found3, _ = sim.detect_deadlock("tarjan")
    if not found3:
        print("\n  [DONE]  System is now DEADLOCK-FREE.")
    
    sim.metrics.throughput_before = 3
    sim.metrics.throughput_after = 2


def interactive_loop():
    banner()
    sim = DeadlockSimulator()

    while True:
        print_menu()
        choice = input("\n  Enter choice: ").strip()

        if choice == "0":
            print("\n  [BYE] Exiting simulator. Goodbye!\n")
            break

        elif choice == "1":
            pid = input("  Process ID (e.g. P1): ").strip()
            try:
                pri = int(input("  Priority (1-10, higher=more important): ").strip())
                rem = float(input("  Remaining execution time (seconds): ").strip())
            except ValueError:
                print("  [!]  Invalid input. Using defaults: priority=1, time=10.0")
                pri, rem = 1, 10.0
            sim.add_process(pid, pri, rem)
            print(f"  [OK]  Process {pid} added.")

        elif choice == "2":
            rid = input("  Resource ID (e.g. R1): ").strip()
            try:
                total = int(input("  Total instances: ").strip())
            except ValueError:
                total = 1
            sim.add_resource(rid, total)
            print(f"  [OK]  Resource {rid} added (total={total}).")

        elif choice == "3":
            pid = input("  Process ID: ").strip()
            rid = input("  Resource ID: ").strip()
            sim.allocate(pid, rid)

        elif choice == "4":
            pid = input("  Process ID: ").strip()
            rid = input("  Resource ID: ").strip()
            sim.release(pid, rid)

        elif choice == "5":
            sim.system_status()

        elif choice == "6":
            sim.wfg.build_from_state(sim.processes, sim.resources)
            sim.wfg.display(sim.processes)

        elif choice == "7":
            found, groups = sim.detect_deadlock("dfs")
            if found:
                print(f"\n  [!]  DEADLOCK DETECTED! Cycle: {groups[0]}")
            else:
                print("\n  [DONE]  No deadlock detected (DFS).")

        elif choice == "8":
            found, groups = sim.detect_deadlock("tarjan")
            if found:
                for g in groups:
                    print(f"\n  [!]  DEADLOCK GROUP: {g}")
            else:
                print("\n  [DONE]  No deadlock detected (Tarjan SCC).")

        elif choice == "9":
            found, groups = sim.detect_deadlock("tarjan")
            if found:
                print(f"\n  [!]  {len(groups)} deadlock group(s) detected.")
                sim.wfg.display(sim.processes)
                strategy = choose_strategy()
                sim.recover(groups, strategy)
                sim.system_status()
            else:
                print("\n  [DONE]  No deadlock found. Recovery not needed.")

        elif choice == "10":
            run_demo(sim)

        elif choice == "11":
            sim.metrics.report()

        else:
            print("  [!]  Invalid option. Try again.")


# -----------------------------------------------------------------------------
# ENTRY POINT
# -----------------------------------------------------------------------------

if __name__ == "__main__":
    interactive_loop()
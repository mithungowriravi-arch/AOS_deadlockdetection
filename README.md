# Deadlock Detection and Recovery Simulator using Wait-For Graph (WFG)

A Python-based simulator for detecting and recovering from deadlocks in operating systems using the Wait-For Graph (WFG) model.

This project implements multiple deadlock detection algorithms and recovery strategies with performance evaluation metrics.

---

# Features

* Wait-For Graph (WFG) construction
* DFS-based cycle detection
* Tarjan’s Strongly Connected Components (SCC) algorithm
* Multiple deadlock recovery strategies
* Severity-aware victim selection mechanism
* Performance metrics analysis
* Interactive command-line simulator
* Academic OS simulation project

---

# Algorithms Implemented

## Deadlock Detection

1. DFS Cycle Detection
2. Tarjan SCC Algorithm

## Recovery Strategies

1. Process Abort
2. Resource Preemption with Rollback
3. Severity-Aware Victim Selection

---

# Severity-Aware Victim Selection

The simulator introduces a weighted severity score function:

σ(Pi) = 3 × |Hi| + 0.5 × Tremi + 2 × πi

Where:

* |Hi| → Number of resources held
* Tremi → Remaining execution time
* πi → Process priority

The process with the minimum severity score is selected as the recovery victim.

---

# Project Structure

```bash
Deadlock-Simulator/
│
├── deadlock_simulator.py
├── README.md
├── paper.pdf
├── ppt/
├── diagrams/
├── output_video/
└── screenshots/
```

---

# Technologies Used

* Python 3.10
* Standard Python Libraries

  * collections
  * time
  * typing
  * copy
  * random

No external dependencies are required.

---

# System Architecture

The simulator contains the following modules:

1. Input / Workload Generator
2. Process & Resource Manager
3. Wait-For Graph Constructor
4. Deadlock Detection Module
5. Recovery Engine
6. Performance Analyzer

---

# How to Run

## Clone Repository

```bash
git clone https://github.com/your-username/deadlock-simulator.git
```

## Navigate to Project Folder

```bash
cd deadlock-simulator
```

## Run the Simulator

```bash
python deadlock_simulator.py
```

---

# Interactive Menu

```text
1. Add process
2. Add resource
3. Allocate resource
4. Release resource
5. Show system status
6. Show Wait-For Graph
7. Detect deadlock (DFS)
8. Detect deadlock (Tarjan SCC)
9. Detect + Auto-Recover
10. Run Demo Scenario
11. Performance Metrics
0. Exit
```

---

# Demo Scenario

The built-in demo simulates a classic circular deadlock:

```text
P1 holds R1 and waits for R2
P2 holds R2 and waits for R3
P3 holds R3 and waits for R1
```

The simulator:

* Detects the deadlock
* Builds the WFG
* Runs DFS and Tarjan SCC
* Applies recovery strategy
* Restores deadlock-free state

---

# Performance Metrics

The simulator records:

* Detection Time
* Recovery Cost
* Throughput
* Total Recoveries
* Total Deadlocks Detected

---

# Complexity Analysis

| Algorithm           | Time Complexity | Space Complexity |
| ------------------- | --------------- | ---------------- |
| DFS Cycle Detection | O(V + E)        | O(V)             |
| Tarjan SCC          | O(V + E)        | O(V)             |

---

# Research Contributions

* Unified deadlock simulator
* Comparative recovery framework
* Severity-aware victim selection
* Dynamic WFG construction
* Quantitative performance evaluation

---

# Future Enhancements

* Distributed deadlock detection
* Machine learning-based prediction
* Kubernetes/container scheduling support
* GUI visualization dashboard
* Real-time OS integration

---

# Screenshots

Add screenshots inside:

```bash
/screenshots
```

Example:

* WFG visualization
* Deadlock detection output
* Recovery execution
* Performance report

---

# Reference Paper

Deadlock Detection and Recovery Simulator Using Wait-For Graph

Author: Mithun R
Department of Computer Technology
Anna University, MIT Campus

---

# Author

## Mithun R

* Department of Computer Technology
* Anna University, MIT Campus
* Chennai, Tamil Nadu, India

---

# License

This project is developed for academic and research purposes.

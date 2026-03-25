# DCIT 403 — Intelligent Traffic Light Controller Agent
## Phase 5 Prototype — Setup & Run Guide

---

### Requirements
- Python 3.8 or higher
- No external libraries required (uses only Python standard library)

---

### How to Run

```bash
python main.py
```

That's it. No installation needed.

---

### What the Simulation Does

The prototype runs **12 agent decision cycles** simulating a real four-way intersection.

Three agents run concurrently:

| Agent | Role |
|---|---|
| `TrafficControllerAgent` | Main agent loop: perceive → decide → act |
| `EmergencyHandlerAgent` | Detects emergency vehicles, sends preemption requests |
| `PedestrianManagerAgent` | Detects button presses, manages crossing phases |

---

### Agent Behaviours You Will See

- **Normal cycle**: Controller reads queue counts, selects the busiest lane, calculates green time, sets signals
- **Emergency interrupt**: EmergencyHandlerAgent fires (~8% chance per tick), sends `EMERGENCY_PREEMPT`, controller halts cycle and clears path
- **Pedestrian crossing**: PedestrianManagerAgent detects button press (~15% chance per tick), sends `PEDESTRIAN_REQUEST`, controller inserts a crossing phase
- **Starvation prevention**: If any lane waits >30 seconds, the controller forces it green regardless of queue size
- **Peak-hour mode**: During configured peak hours, green times are extended by 3 seconds

---

### How It Maps to Prometheus Design

| Prometheus Concept | Implementation |
|---|---|
| Percepts | `env.sense_queues()`, `inbox.get()`, random event simulation |
| Actions | `env.set_signal()`, `inbox.put()`, `log_event()` |
| Plans | `normal_cycle_plan()`, `emergency_preempt_plan()`, `pedestrian_crossing_plan()` |
| Beliefs | `lane_queue_counts`, `lane_wait_times`, `peak_hour_active` |
| Agent communication | `queue.Queue` message passing with structured `Message` objects |
| Multi-agent | Three `threading.Thread` agents running concurrently |

---

### Output Guide

Each line is prefixed with a timestamp, agent name, and action type:

```
[HH:MM:SS] [TrafficControllerAgent    ] PERCEPT: Queues — North: 5, South: 2, ...
[HH:MM:SS] [TrafficControllerAgent    ] DECIDE : Serving North lane for 10s
[HH:MM:SS] [TrafficControllerAgent    ] ACTION : SetSignal North → GREEN
[HH:MM:SS] [EmergencyHandlerAgent     ] PERCEPT: Emergency signal — Ambulance from South!
[HH:MM:SS] [TrafficControllerAgent    ] ACTION : Sent PREEMPT_ACKNOWLEDGED → EmergencyHandlerAgent
```

Color coding (terminal):
- **Cyan** — TrafficControllerAgent
- **Red** — EmergencyHandlerAgent  
- **Green** — PedestrianManagerAgent
- **Magenta** — Pedestrian crossing phase
- **Blue** — Event log entries

---

### Adjusting Parameters

Edit the constants at the top of `main.py`:

```python
BASE_GREEN_TIME   = 8     # base green duration (seconds)
MAX_WAIT_THRESH   = 30    # starvation threshold
CROSSING_DURATION = 6     # pedestrian crossing time
PEAK_HOURS        = [(7, 9), (17, 19)]  # peak hour windows
```

Increase emergency/pedestrian probability for more frequent events:
```python
if random.random() < 0.08:   # EmergencyHandlerAgent — raise to 0.3 for more events
if random.random() < 0.15:   # PedestrianManagerAgent — raise to 0.4 for more events
```

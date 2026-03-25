"""
DCIT 403 - Intelligent Traffic Light Controller Agent
Prometheus Methodology - Phase 5 Prototype

Agents:
  - TrafficControllerAgent  (primary decision-maker)
  - EmergencyHandlerAgent   (event-driven interrupt)
  - PedestrianManagerAgent  (pedestrian crossing coordinator)

Run:  python main.py
"""

import time
import random
import threading
import queue
import datetime
from dataclasses import dataclass, field
from typing import Optional
from enum import Enum

# ─────────────────────────────────────────────
#  ENUMS & CONSTANTS
# ─────────────────────────────────────────────

class Lane(Enum):
    NORTH = "North"
    SOUTH = "South"
    EAST  = "East"
    WEST  = "West"

class SignalState(Enum):
    RED    = "🔴 RED   "
    YELLOW = "🟡 YELLOW"
    GREEN  = "🟢 GREEN "

class Phase(Enum):
    NORMAL     = "Normal"
    EMERGENCY  = "Emergency"
    PEDESTRIAN = "Pedestrian"
    ALL_RED    = "AllRed"

class Side(Enum):
    NORTH = "North"
    SOUTH = "South"
    EAST  = "East"
    WEST  = "West"

# Config
BASE_GREEN_TIME   = 8     # seconds (shortened for demo)
MAX_GREEN_TIME    = 15
MIN_GREEN_TIME    = 4
MAX_WAIT_THRESH   = 30    # starvation threshold (seconds)
YELLOW_TIME       = 2
ALL_RED_TIME      = 1
CROSSING_DURATION = 6
PEAK_HOURS        = [(7, 9), (17, 19)]
EMERGENCY_CLEAR   = 5     # seconds of emergency green

# ─────────────────────────────────────────────
#  MESSAGE TYPES
# ─────────────────────────────────────────────

@dataclass
class Message:
    msg_type: str
    sender: str
    receiver: str
    payload: dict = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.datetime.now().strftime("%H:%M:%S"))

# ─────────────────────────────────────────────
#  LOGGER
# ─────────────────────────────────────────────

def log(agent: str, text: str, color: str = ""):
    colors = {
        "cyan":   "\033[96m",
        "yellow": "\033[93m",
        "green":  "\033[92m",
        "red":    "\033[91m",
        "blue":   "\033[94m",
        "magenta":"\033[95m",
        "white":  "\033[97m",
        "":       "\033[0m",
    }
    reset = "\033[0m"
    ts = datetime.datetime.now().strftime("%H:%M:%S")
    c = colors.get(color, "")
    print(f"{c}[{ts}] [{agent:26s}] {text}{reset}")

# ─────────────────────────────────────────────
#  ENVIRONMENT (shared world state)
# ─────────────────────────────────────────────

class Environment:
    """Simulates the physical intersection environment."""

    def __init__(self):
        self.queue_counts = {lane: random.randint(0, 8) for lane in Lane}
        self.signal_states = {lane: SignalState.RED for lane in Lane}
        self.pedestrian_signal_active = False
        self.emergency_active = False
        self.lock = threading.Lock()

    def sense_queues(self) -> dict:
        """Simulate sensor reading with small random changes."""
        with self.lock:
            for lane in Lane:
                delta = random.randint(-2, 4)
                self.queue_counts[lane] = max(0, min(20, self.queue_counts[lane] + delta))
            return dict(self.queue_counts)

    def set_signal(self, lane: Lane, state: SignalState):
        with self.lock:
            self.signal_states[lane] = state

    def get_signals(self) -> dict:
        with self.lock:
            return dict(self.signal_states)

    def print_intersection(self, active_lane=None, phase=Phase.NORMAL):
        signals = self.get_signals()
        queues  = self.queue_counts
        print("\n" + "─" * 58)
        print(f"  {'INTERSECTION STATE':^54}")
        print("─" * 58)
        for lane in Lane:
            sig = signals[lane].value
            q   = queues[lane]
            bar = "█" * q + "░" * (20 - q)
            marker = " ◄ ACTIVE" if lane == active_lane else ""
            print(f"  {lane.value:<6}  {sig}   Queue: [{bar}] {q:>2}{marker}")
        if self.pedestrian_signal_active:
            print(f"\n  🚶 PEDESTRIAN CROSSING ACTIVE")
        print("─" * 58 + "\n")

# ─────────────────────────────────────────────
#  PEDESTRIAN MANAGER AGENT
# ─────────────────────────────────────────────

class PedestrianManagerAgent(threading.Thread):
    """
    Percepts : PedestrianButtonPress(side)  [simulated randomly]
               CROSSING_GRANTED message
    Actions  : SendMessage(PEDESTRIAN_REQUEST)
               ActivatePedestrianSignal
               DeactivatePedestrianSignal
               SendMessage(CROSSING_DONE)
    """

    def __init__(self, env: Environment, inbox: queue.Queue, controller_inbox: queue.Queue):
        super().__init__(daemon=True)
        self.name_tag = "PedestrianManagerAgent"
        self.env = env
        self.inbox = inbox
        self.controller_inbox = controller_inbox
        self.pending = queue.Queue()
        self.running = True

    def run(self):
        log(self.name_tag, "Started. Monitoring crossing buttons.", "green")
        cycle = 0
        while self.running:
            time.sleep(2)
            cycle += 1

            # PERCEPT: randomly simulate a button press every ~10 cycles
            if random.random() < 0.15:
                side = random.choice(list(Side))
                log(self.name_tag, f"PERCEPT: Button pressed — {side.value} side", "green")
                if self.pending.empty():
                    self.pending.put(side)
                    msg = Message("PEDESTRIAN_REQUEST", self.name_tag,
                                  "TrafficControllerAgent", {"side": side.value})
                    self.controller_inbox.put(msg)
                    log(self.name_tag, f"ACTION : Sent PEDESTRIAN_REQUEST({side.value}) → Controller", "green")

            # PERCEPT: check inbox for CROSSING_GRANTED
            try:
                msg = self.inbox.get_nowait()
                if msg.msg_type == "CROSSING_GRANTED":
                    duration = msg.payload.get("duration_seconds", CROSSING_DURATION)
                    side = self.pending.get() if not self.pending.empty() else Side.NORTH
                    log(self.name_tag, f"PERCEPT: CROSSING_GRANTED for {side.value} ({duration}s)", "green")

                    # ACTION: activate pedestrian signal
                    log(self.name_tag, f"ACTION : Activating pedestrian signal — {side.value} side 🚶", "green")
                    self.env.pedestrian_signal_active = True
                    time.sleep(duration)
                    self.env.pedestrian_signal_active = False
                    log(self.name_tag, f"ACTION : Deactivating pedestrian signal", "green")

                    # ACTION: notify controller crossing is done
                    done_msg = Message("CROSSING_DONE", self.name_tag,
                                       "TrafficControllerAgent", {"side": side.value})
                    self.controller_inbox.put(done_msg)
                    log(self.name_tag, "ACTION : Sent CROSSING_DONE → Controller", "green")
            except queue.Empty:
                pass

    def stop(self):
        self.running = False

# ─────────────────────────────────────────────
#  EMERGENCY HANDLER AGENT
# ─────────────────────────────────────────────

class EmergencyHandlerAgent(threading.Thread):
    """
    Percepts : EmergencySignal(direction, vehicle_type)  [simulated randomly]
               PREEMPT_ACKNOWLEDGED message
    Actions  : SendMessage(EMERGENCY_PREEMPT)
               SendMessage(VEHICLE_CLEARED)
    """

    def __init__(self, env: Environment, inbox: queue.Queue, controller_inbox: queue.Queue):
        super().__init__(daemon=True)
        self.name_tag = "EmergencyHandlerAgent"
        self.env = env
        self.inbox = inbox
        self.controller_inbox = controller_inbox
        self.running = True

    def run(self):
        log(self.name_tag, "Started. Monitoring emergency transponder.", "red")
        while self.running:
            time.sleep(3)

            # PERCEPT: randomly simulate an emergency vehicle signal (~8% chance)
            if random.random() < 0.08 and not self.env.emergency_active:
                direction = random.choice(list(Lane))
                vehicle   = random.choice(["Ambulance", "Fire Truck", "Police"])
                log(self.name_tag, f"PERCEPT: Emergency signal — {vehicle} approaching from {direction.value}!", "red")

                # ACTION: send EMERGENCY_PREEMPT to controller
                msg = Message("EMERGENCY_PREEMPT", self.name_tag,
                              "TrafficControllerAgent",
                              {"direction": direction.value, "vehicle_type": vehicle, "eta_seconds": 8})
                self.controller_inbox.put(msg)
                log(self.name_tag, f"ACTION : Sent EMERGENCY_PREEMPT({direction.value}) → Controller", "red")

                # PERCEPT: wait for acknowledgement
                try:
                    ack = self.inbox.get(timeout=10)
                    if ack.msg_type == "PREEMPT_ACKNOWLEDGED":
                        log(self.name_tag, f"PERCEPT: PREEMPT_ACKNOWLEDGED received. Clearance time: {ack.payload.get('clearance_time')}s", "red")
                        time.sleep(EMERGENCY_CLEAR)

                        # ACTION: notify vehicle has cleared
                        cleared = Message("VEHICLE_CLEARED", self.name_tag,
                                          "TrafficControllerAgent", {"direction": direction.value})
                        self.controller_inbox.put(cleared)
                        log(self.name_tag, f"ACTION : Sent VEHICLE_CLEARED({direction.value}) → Controller", "red")
                except queue.Empty:
                    log(self.name_tag, "WARNING: No acknowledgement received from Controller.", "red")

            # check for any other inbound messages
            try:
                msg = self.inbox.get_nowait()
                if msg.msg_type == "RESUME_NORMAL_CYCLE":
                    log(self.name_tag, "PERCEPT: Received RESUME_NORMAL_CYCLE. Standby.", "red")
            except queue.Empty:
                pass

    def stop(self):
        self.running = False

# ─────────────────────────────────────────────
#  TRAFFIC CONTROLLER AGENT  (primary)
# ─────────────────────────────────────────────

class TrafficControllerAgent:
    """
    Percepts : VehicleQueueCount, TimeOfDay,
               EMERGENCY_PREEMPT, PEDESTRIAN_REQUEST,
               VEHICLE_CLEARED, CROSSING_DONE
    Actions  : SetSignal, SendMessage, LogEvent
    Plans    : NormalCyclePlan, EmergencyPreemptPlan, PedestrianCrossingPlan
    """

    def __init__(self, env: Environment,
                 inbox: queue.Queue,
                 emergency_inbox: queue.Queue,
                 pedestrian_inbox: queue.Queue):
        self.name_tag   = "TrafficControllerAgent"
        self.env        = env
        self.inbox      = inbox
        self.emergency_inbox  = emergency_inbox
        self.pedestrian_inbox = pedestrian_inbox

        # Beliefs
        self.lane_queue_counts = {lane: 0 for lane in Lane}
        self.lane_wait_times   = {lane: 0.0 for lane in Lane}
        self.current_phase     = Phase.NORMAL
        self.peak_hour_active  = False
        self.cycle_count       = 0
        self.event_log         = []

        self.lanes_order = list(Lane)  # cycle order

    # ── ACTIONS ──────────────────────────────

    def set_all_red(self):
        for lane in Lane:
            self.env.set_signal(lane, SignalState.RED)

    def set_signal(self, lane: Lane, state: SignalState):
        self.env.set_signal(lane, state)
        self.log_event("SetSignal", f"{lane.value} → {state.name}")

    def log_event(self, event_type: str, detail: str):
        entry = {"time": datetime.datetime.now().strftime("%H:%M:%S"),
                 "event": event_type, "detail": detail}
        self.event_log.append(entry)
        log(self.name_tag, f"LOG    : [{event_type}] {detail}", "blue")

    def send_message(self, target_inbox: queue.Queue, msg: Message):
        target_inbox.put(msg)
        log(self.name_tag, f"ACTION : Sent {msg.msg_type} → {msg.receiver}", "cyan")

    # ── PERCEPTS ─────────────────────────────

    def sense(self):
        """Perceive: read queue counts and update beliefs."""
        self.lane_queue_counts = self.env.sense_queues()
        hour = datetime.datetime.now().hour
        self.peak_hour_active = any(s <= hour < e for s, e in PEAK_HOURS)
        log(self.name_tag,
            f"PERCEPT: Queues — " +
            ", ".join(f"{l.value}: {self.lane_queue_counts[l]}" for l in Lane) +
            f" | Peak: {self.peak_hour_active}", "cyan")

    def check_messages(self) -> Optional[Message]:
        """Non-blocking check of message inbox."""
        try:
            return self.inbox.get_nowait()
        except queue.Empty:
            return None

    # ── DECISION ─────────────────────────────

    def select_next_lane(self) -> Lane:
        """Choose lane: starvation check first, then highest queue."""
        # Starvation prevention
        for lane in Lane:
            if self.lane_wait_times[lane] >= MAX_WAIT_THRESH:
                log(self.name_tag,
                    f"DECIDE : Lane {lane.value} starved ({self.lane_wait_times[lane]:.0f}s). Forcing green.", "cyan")
                return lane

        # Weighted by queue count
        return max(Lane, key=lambda l: self.lane_queue_counts[l])

    def calculate_green_time(self, lane: Lane) -> int:
        """Calculate green time proportional to queue density."""
        q = self.lane_queue_counts[lane]
        max_q = max(self.lane_queue_counts.values()) or 1
        extra = int((q / max_q) * (MAX_GREEN_TIME - BASE_GREEN_TIME))
        green = BASE_GREEN_TIME + extra
        if self.peak_hour_active:
            green = min(green + 3, MAX_GREEN_TIME)
        return max(MIN_GREEN_TIME, min(green, MAX_GREEN_TIME))

    # ── PLANS ────────────────────────────────

    def normal_cycle_plan(self):
        """Plan: serve lanes dynamically based on queue density."""
        self.cycle_count += 1
        log(self.name_tag, f"═══ CYCLE {self.cycle_count} START (NormalCyclePlan) ═══", "white")

        self.sense()

        # Check inbox BEFORE selecting lane (priority messages interrupt)
        msg = self.check_messages()
        if msg:
            if msg.msg_type == "EMERGENCY_PREEMPT":
                self.emergency_preempt_plan(msg)
                return
            elif msg.msg_type == "PEDESTRIAN_REQUEST":
                self.pedestrian_crossing_plan(msg)

        # DECIDE: pick lane
        lane = self.select_next_lane()
        green_time = self.calculate_green_time(lane)
        log(self.name_tag,
            f"DECIDE : Serving {lane.value} lane for {green_time}s "
            f"(queue={self.lane_queue_counts[lane]})", "cyan")

        # ACTION: set signals
        self.set_all_red()
        self.set_signal(lane, SignalState.GREEN)
        self.env.print_intersection(active_lane=lane, phase=Phase.NORMAL)

        # Wait green time, check for interrupts mid-phase
        for _ in range(green_time):
            time.sleep(1)
            msg = self.check_messages()
            if msg and msg.msg_type == "EMERGENCY_PREEMPT":
                log(self.name_tag, "DECIDE : Emergency interrupt mid-phase!", "cyan")
                self.set_signal(lane, SignalState.RED)
                self.emergency_preempt_plan(msg)
                return

        # Update wait times
        for l in Lane:
            if l == lane:
                self.lane_wait_times[l] = 0.0
            else:
                self.lane_wait_times[l] += green_time

        # ACTION: yellow transition
        self.set_signal(lane, SignalState.YELLOW)
        log(self.name_tag, f"ACTION : {lane.value} → YELLOW ({YELLOW_TIME}s)", "cyan")
        time.sleep(YELLOW_TIME)

        # ACTION: all red clearance
        self.set_all_red()
        time.sleep(ALL_RED_TIME)

        # Check for pedestrian request after phase
        msg = self.check_messages()
        if msg and msg.msg_type == "PEDESTRIAN_REQUEST":
            self.pedestrian_crossing_plan(msg)

    def emergency_preempt_plan(self, msg: Message):
        """Plan: immediately clear intersection for emergency vehicle."""
        direction_name = msg.payload.get("direction")
        vehicle = msg.payload.get("vehicle_type", "Emergency Vehicle")
        log(self.name_tag,
            f"⚠ EmergencyPreemptPlan: {vehicle} from {direction_name}!", "red")

        self.current_phase = Phase.EMERGENCY
        self.env.emergency_active = True

        # ACTION: all red clearance
        self.set_all_red()
        log(self.name_tag, "ACTION : All lanes → RED (clearance)", "red")
        time.sleep(ALL_RED_TIME * 2)

        # ACTION: grant green to emergency lane
        emergency_lane = next((l for l in Lane if l.value == direction_name), Lane.NORTH)
        self.set_signal(emergency_lane, SignalState.GREEN)
        self.env.print_intersection(active_lane=emergency_lane, phase=Phase.EMERGENCY)
        log(self.name_tag, f"ACTION : {emergency_lane.value} → GREEN for emergency vehicle 🚨", "red")

        # ACTION: send acknowledgement
        ack = Message("PREEMPT_ACKNOWLEDGED", self.name_tag, "EmergencyHandlerAgent",
                      {"status": "granted", "clearance_time": EMERGENCY_CLEAR})
        self.send_message(self.emergency_inbox, ack)

        # PERCEPT: wait for VEHICLE_CLEARED
        log(self.name_tag, "PERCEPT: Waiting for VEHICLE_CLEARED...", "red")
        timeout = EMERGENCY_CLEAR + 5
        start = time.time()
        cleared = False
        while time.time() - start < timeout:
            try:
                response = self.inbox.get(timeout=1)
                if response.msg_type == "VEHICLE_CLEARED":
                    log(self.name_tag, f"PERCEPT: VEHICLE_CLEARED received.", "red")
                    cleared = True
                    break
            except queue.Empty:
                pass

        # ACTION: resume normal
        self.set_all_red()
        self.env.emergency_active = False
        resume = Message("RESUME_NORMAL_CYCLE", self.name_tag, "EmergencyHandlerAgent", {})
        self.send_message(self.emergency_inbox, resume)
        self.current_phase = Phase.NORMAL
        log(self.name_tag, "ACTION : Resuming NormalCyclePlan.", "red")

    def pedestrian_crossing_plan(self, msg: Message):
        """Plan: safely insert a pedestrian crossing phase."""
        side = msg.payload.get("side", "North")
        log(self.name_tag, f"PedestrianCrossingPlan: Request from {side} side.", "magenta")

        self.current_phase = Phase.PEDESTRIAN

        # ACTION: all red
        self.set_all_red()
        log(self.name_tag, "ACTION : All lanes → RED for pedestrian crossing", "magenta")
        time.sleep(ALL_RED_TIME)

        # ACTION: grant crossing
        grant = Message("CROSSING_GRANTED", self.name_tag, "PedestrianManagerAgent",
                        {"duration_seconds": CROSSING_DURATION, "side": side})
        self.send_message(self.pedestrian_inbox, grant)

        # PERCEPT: wait for CROSSING_DONE
        log(self.name_tag, "PERCEPT: Waiting for CROSSING_DONE...", "magenta")
        try:
            done = self.inbox.get(timeout=CROSSING_DURATION + 5)
            if done.msg_type == "CROSSING_DONE":
                log(self.name_tag, f"PERCEPT: CROSSING_DONE received.", "magenta")
        except queue.Empty:
            log(self.name_tag, "WARNING: CROSSING_DONE timeout. Resuming.", "magenta")

        self.current_phase = Phase.NORMAL
        log(self.name_tag, "ACTION : Resuming NormalCyclePlan.", "magenta")

    # ── MAIN LOOP ────────────────────────────

    def run(self, cycles: int = 12):
        log(self.name_tag, "Started. Running NormalCyclePlan.", "cyan")
        for _ in range(cycles):
            self.normal_cycle_plan()

        # Final report
        self.print_summary()

    def print_summary(self):
        print("\n" + "═" * 58)
        print(f"  {'SIMULATION COMPLETE — EVENT LOG':^54}")
        print("═" * 58)
        print(f"  Total cycles run   : {self.cycle_count}")
        print(f"  Total events logged: {len(self.event_log)}")
        print(f"\n  Final Queue Counts:")
        for lane, count in self.env.sense_queues().items():
            print(f"    {lane.value:<6}: {count} vehicles")
        print(f"\n  Final Wait Times:")
        for lane, wait in self.lane_wait_times.items():
            print(f"    {lane.value:<6}: {wait:.1f}s")
        print("═" * 58 + "\n")

# ─────────────────────────────────────────────
#  MAIN — Wire up agents and run simulation
# ─────────────────────────────────────────────

def main():
    print("\n" + "═" * 58)
    print("  DCIT 403 — Intelligent Traffic Light Controller")
    print("  Prometheus Methodology — Phase 5 Prototype")
    print("═" * 58 + "\n")

    # Shared environment
    env = Environment()

    # Message queues (inboxes)
    controller_inbox  = queue.Queue()
    emergency_inbox   = queue.Queue()
    pedestrian_inbox  = queue.Queue()

    # Instantiate agents
    controller = TrafficControllerAgent(
        env, controller_inbox, emergency_inbox, pedestrian_inbox
    )
    emergency_agent = EmergencyHandlerAgent(
        env, emergency_inbox, controller_inbox
    )
    pedestrian_agent = PedestrianManagerAgent(
        env, pedestrian_inbox, controller_inbox
    )

    # Start reactive agents as background threads
    emergency_agent.start()
    pedestrian_agent.start()

    # Run controller (primary agent loop) — 12 cycles
    controller.run(cycles=12)

    print("Simulation ended. All agents shutting down.")

if __name__ == "__main__":
    main()

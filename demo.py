import sys
import main

# Strip colors for cleaner file output
def log_no_color(agent, text, color=""):
    import datetime
    ts = datetime.datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] [{agent:26s}] {text}")

main.log = log_no_color

# Override cycles to 3 for a quick demo
original_run = main.TrafficControllerAgent.run
main.TrafficControllerAgent.run = lambda self, cycles=12: original_run(self, cycles=3)

if __name__ == "__main__":
    with open("demo_output.txt", "w", encoding="utf-8") as f:
        sys.stdout = f
        main.main()

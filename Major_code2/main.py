from task1_usb_init import init_uart
from task2_env_read import run_env_read
from task3_element_select import run_element_select
from task4_spectro_sequence import run_spectro_sequence
import time

def main():
    print("\n" + "#" * 60)
    print("#  SPECTROSCOPY CONTROLLER -- INITIALIZATION & TEST")
    print("#" * 60)
    print()
    time.sleep(0.5)
    
    conn = init_uart()          # Task 1 — connect, keep alive
    try:
        run_env_read(conn)      # Task 2 — read 3 sensors
        time.sleep(0.5)
        run_element_select(conn) # Task 3 — select all 45 elements
        time.sleep(0.5)
        run_spectro_sequence(conn) # Task 4 — full spectroscopy acquisition sequence
    finally:
        time.sleep(0.3)
        conn.close()            # Close only after all tasks done
        print("\n  ✓ Connection closed.")
        print("\n" + "#" * 60)
        print("#  ALL TASKS COMPLETE")
        print("#" * 60 + "\n")

if __name__ == "__main__":
    main()

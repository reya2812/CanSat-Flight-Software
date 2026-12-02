# ground_config.py - ground-station display settings.  [BENCH DEFAULT] all values.

DISPLAY_PERIOD_MS = 1000   # console refresh period
DISPLAY_ANSI_CLEAR = False # True: clear the screen each refresh (works in mpremote/screen, not in Thonny)
CSV_OUTPUT = True          # print one machine-readable "TLM,..." line per new packet (read by tools/ground_logger.py)
LOOP_SLEEP_MS = 2

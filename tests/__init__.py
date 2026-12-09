# Tests use a fixed UTC+3 time zone so that expected publish times are deterministic.
import os

os.environ.setdefault("TIMEZONE", "+03:00")

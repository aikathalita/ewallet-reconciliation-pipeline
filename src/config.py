"""Pipeline settings, each written in one place only."""

# How many days after the transaction date a bank record may still arrive.
# Must be at least 2, because the simulated data includes 2-day delays.
MATCH_WINDOW_DAYS = 3

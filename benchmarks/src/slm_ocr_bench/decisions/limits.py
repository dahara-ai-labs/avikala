"""Every constant of the bench, in one place: the parts, the cut-offs and the
limits of the milestone 15 choices (C352 to C355, C359)."""

from typing import Literal

# The three parts (C353), in the order they are opened, with the percentage of
# the units each is dealt. The test part has the rest.
Part = Literal["choose", "calibrate", "test"]
CHOOSE_PERCENT = 20
CALIBRATE_PERCENT = 30

# One seed for the split, the resamples and every draw.
SEED = 20261227

# Intervals: a percentile bootstrap over units.
BOOTSTRAP_RESAMPLES = 10_000
INTERVAL_LEVEL = 0.95
CALIBRATION_BINS = 10

# Confidently wrong (C352).
CONFIDENT = 0.90
MAX_CONFIDENTLY_WRONG = 0.02
MIN_CONFIDENT_ANSWERS = 150
MIN_CONFIDENT_UNITS = 100

# Cut-offs (C354).
CUT_OFFS = (0.60, 0.70, 0.80, 0.90, 0.95)
FAILURE_CHANCE = 0.10
# The only targets: the usual one, and a stricter one that is set only where the
# calibration part has so many units.
USUAL_TARGET = 0.05
STRICT_TARGET = 0.02
MIN_UNITS_FOR_STRICT_TARGET = 300

# Stress checks (C355): the share of the answers each may not exceed.
# Probabilities this close in both orders are the same: the order is not read.
SAME_PROBABILITY = 1e-6
MAX_CHANGED_BY_WORDING = 0.05
MAX_CHANGED_BY_ORDER = 0.05
MAX_CONFIDENT_WITHOUT_EVIDENCE = 0.05

# The labels a decision needs to be tested (C359).
MIN_LABELS = 600
MIN_UNITS = 400
MIN_LABELS_PER_ANSWER = 60

# How far the probabilities of one answer may be from summing to 1.
SUM_TOLERANCE = 0.01

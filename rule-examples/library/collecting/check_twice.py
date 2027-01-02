"""Report the members whose fine for one loan would be collected twice."""

import csv
import sys
from collections import Counter

with open(sys.argv[1], encoding="utf-8") as file:
    fines = Counter((row["member"], row["loan"]) for row in csv.DictReader(file))
for (member, loan), times in fines.items():
    if times > 1:
        print(f"{member} would pay {times} times for loan {loan}")

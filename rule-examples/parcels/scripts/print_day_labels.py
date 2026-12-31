"""Print the sending day for the label printer, for the shop's scheduled run every night."""

from datetime import date

from sending_day import sending_day

if __name__ == "__main__":
    print(sending_day(date.today()).isoformat())

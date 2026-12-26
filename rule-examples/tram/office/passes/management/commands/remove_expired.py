"""Remove the passes that a ticket machine reports as expired."""

import json
from pathlib import Path
from typing import TypedDict

from django.core.management.base import BaseCommand

from passes.models import Pass


class MachineRecord(TypedDict):
    """One record of the ticket machine's export, under the maker's field names."""

    name: str  # The pass number.
    valid: int  # 1 when the pass has expired.


class Command(BaseCommand):
    help = "Remove the passes that a ticket machine reports as expired."

    def add_arguments(self, parser):
        parser.add_argument("export", type=Path)

    def handle(self, *args, **options):
        records: list[MachineRecord] = json.loads(options["export"].read_text())
        expired = [record["name"] for record in records if record["valid"] == 1]
        Pass.objects.filter(number__in=expired).delete()

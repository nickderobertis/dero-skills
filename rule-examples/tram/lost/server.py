"""Take the reports of things passengers lost."""

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict

app = FastAPI()


class Report(BaseModel):
    """Every field is required, and a report with any other field is answered 422."""

    model_config = ConfigDict(extra="forbid")

    line: int
    day: str
    thing: str


@app.post("/lost")
def take(report: Report) -> dict[str, str]:
    return {"thanks": report.thing}

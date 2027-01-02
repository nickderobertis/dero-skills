"""Write the sheet a shift starts with."""


# The heading of the sheet.
def heading(day: str, trams: list[str]) -> str:
    return f"{day}: {len(trams)} trams"


def day_sheet(day: str, trams: list[str], drivers: dict[str, str]) -> str:
    # List every tram with its driver.
    rows = []
    for tram in sorted(trams):
        driver = drivers.get(tram, "nobody")
        rows.append(f"{tram}  {driver}")
    return "\n".join([heading(day, trams), *rows])

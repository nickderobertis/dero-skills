from day_sheet import day_sheet


def test_the_sheet_lists_the_trams():
    sheet = day_sheet("Monday", ["12", "07"], {"07": "Ada"})
    # The heading, then the trams in order.
    assert sheet.startswith("Monday: 2 trams\n")
    assert sheet.index("07") < sheet.index("12")
    assert sheet.endswith("12  nobody")

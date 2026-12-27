"""freefall 3262: after a long Guide answer the follow-up question knew only its first
600 characters, so not the last instruction and not what was pointed at."""

from openpa.server.session import remembered_answer


def test_a_long_answer_keeps_its_start_its_end_and_what_was_pointed_at():
    lines = [f'answer "{"Open the report. " * 60}Then press Filters."', 'point #2 "Filters"']
    kept = remembered_answer(lines)
    assert kept.startswith('answer "Open the report.') and "[...]" in kept
    assert kept.endswith('Then press Filters."; point #2 "Filters"')
    assert len(kept) <= 600


def test_a_short_answer_is_kept_as_it_is():
    assert remembered_answer(['say "Press OK"', 'point 3 4 "OK"']) == 'say "Press OK"; point 3 4 "OK"'
    assert remembered_answer([]) == "(nothing)"

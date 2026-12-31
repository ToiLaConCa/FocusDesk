"""Which kinds of questions (`questions.dang`, CONTRACT C26) the app asks. Lessons, practice, the offline copy and every
count on screen use this one condition, so they always speak of the same questions.
"""

# For `dang IN ...`: constants, so they may be joined into SQL text.
ASKED_KINDS = "('trac_nghiem', 'tu_go', 'lat_the', 'liet_ke')"
CHOICE_KINDS = "('trac_nghiem')"  # The boss: a hit needs a choice, and nobody grades their own fight.

DROPPED = "bo"  # `questions.report_reason` of what the student put aside while looking through (CONTRACT C30).
BY_HAND = "tay"  # `questions.origin` of what the student typed in.
BY_RULES = "luat"  # `questions.origin` of what the rule generator made (CONTRACT C27).

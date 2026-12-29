"""Composition: turn a verse and, when there is one, the teacher's passage into a lesson.

The model writes exactly four things, each validated before a lesson can exist:
"What it means", the thought and the question under Mananam, and a condensation of
the teacher's passage made from that passage alone. The verse is copied from the canon
and never passes through this package's model calls on its way to the lesson
(M-5, M-7, M-8).
"""

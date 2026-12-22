"""Background work.

Empty on purpose. The order lifecycle is calculated from timestamps when an
order is read (see docs/DECISIONS.md, D-004), so no background worker process
is needed. Anything that does need to run in the background goes here.
"""

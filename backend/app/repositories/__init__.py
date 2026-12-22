"""Database queries, one module per model.

Repositories only read and write rows. They contain no business rules, and
every query that touches user data takes the owning user's id, so one user can
never read another user's cart or orders.
"""

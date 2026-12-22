-- Runs once, when the PostgreSQL container's data volume is first created.
-- A separate database for automated tests, so tests never touch dev data.
CREATE DATABASE twiggy_test;

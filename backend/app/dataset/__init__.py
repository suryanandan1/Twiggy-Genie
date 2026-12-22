"""The official Twiggy Genie dataset (v1): fetching, loading, validating and
normalising it.

Pipeline (each step is a script in backend/scripts/):

    fetch_dataset.py     download + checksum + safe extraction -> data/raw/
    validate_dataset.py  check the raw files, print a report
    prepare_dataset.py   validate, normalise -> data/processed/ + manifest.json

Dataset text (names, descriptions, intent text) is DATA. Nothing in this
package ever evaluates, executes or follows it.
"""

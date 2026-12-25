# Demo repository

A tiny order importer with one seeded bug: CSV import fails when a row has an empty date.
The expected behaviour is that an empty date becomes `None`.

"""How many matches still need the pipeline (status new or downloaded). Prints the number."""

import db

client = db.client()
print(len(db.matches_with_status(client, "new")) + len(db.matches_with_status(client, "downloaded")))

"""Derive the migration replay's actual authorized CSV publication consumer."""

import argparse
import ast
from pathlib import Path

from apply_submitted import require, tagged


HANDOFF_SHA256 = "sha256:46d1d53f8617b28314d2bb695f8143ef81b63bdfb5efd4966263a152c83549cf"
LOOKUP = '''def registered_csv_media_type(cursor, representation):
    cursor.execute("""SELECT revision, csv_media_type
                      FROM tc_report_extensions.report_representation_revisions
                      WHERE representation=%s""", (representation,))
    media = cursor.fetchone()
    if media != (2, "text/csv"):
        raise ValueError("The active report representation lacks its installed CSV metadata")
    return media[1]


'''
ANCHOR = '    if scope["representation"] == "rows_and_csv":\n        artifact = csv_bytes(rows)\n'
SEND = 'body=artifact, media="text/csv")'


def derive(before):
    require(tagged(before) == HANDOFF_SHA256, "The existing real private publication path changed")
    text = before.decode("utf-8")
    require(text.count("def complete(") == text.count(ANCHOR) == text.count(SEND) == 1,
            "The single authorized CSV publication seam moved")
    body = text.replace("def complete(", LOOKUP + "def complete(").replace(
        ANCHOR, ANCHOR.replace("        artifact", '        media_type = registered_csv_media_type(cursor, scope["representation"])\n        artifact')).replace(
        SEND, "body=artifact, media=media_type)")
    ast.parse(body)
    return body.encode("utf-8")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("pinned_handoff", type=Path)
    cli.add_argument("fresh_output", type=Path)
    args = cli.parse_args()
    after = derive(args.pinned_handoff.read_bytes())
    with args.fresh_output.open("xb") as target:
        target.write(after)
    print(tagged(after))

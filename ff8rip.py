#!/usr/bin/env python3
"""
ff8rip - batch-rip 3D models from the PlayStation version of Final Fantasy VIII.

Usage:
    python ff8rip.py "Final Fantasy VIII (Disc 1).cue" -o out/
    python ff8rip.py --sample "Final Fantasy VIII (Disc 1).cue"

--sample writes ff8sample_discN.zip next to the current folder: a small, representative
part of the disc (all battle monsters/characters/weapons, a spread of everything else, and
an index of the whole disc) for developing and debugging ff8rip without the full image.

Inputs: .cue (+ .bin), .bin, .iso, .bin.ecm, an extracted FF8DISCn.IMG, or a sample zip.
"""
import argparse
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from ff8img import open_input  # noqa: E402


def log(*a, **k):
    print(*a, **k, flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("discs", nargs="+", help="disc images (one per disc), FF8DISCn.IMG files or sample zips")
    ap.add_argument("-o", "--out", default="ff8rip_out", help="output folder (default: ff8rip_out)")
    ap.add_argument("--sample", action="store_true",
                    help="instead of ripping, write ff8sample_discN.zip with a small part of each disc")
    ap.add_argument("--tmp", help="folder for temporary files (decoded .ecm images need ~700 MB)")
    args = ap.parse_args()

    with tempfile.TemporaryDirectory(dir=args.tmp) as tmp:
        for path in args.discs:
            log(f"{path}:")
            img, extra = open_input(path, tmp, log)
            if args.sample:
                from sample import make_sample
                out = f"ff8sample_disc{img.disc or 0}.zip"
                make_sample(img, extra, out, log)
            else:
                raise SystemExit("Ripping isn't implemented yet - run with --sample for now.")
            img.close()


if __name__ == "__main__":
    main()

"""Stop this lab; optionally remove its containers/networks while retaining volumes."""
import argparse
from deploy import PREFIX, run

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--remove-containers", action="store_true")
    args = parser.parse_args()
    for profile in ("baseline", "hardened", "cluster"):
        run(["docker", "compose", "-p", PREFIX + "-" + profile,
             "-f", "compose." + profile + ".yaml",
             *(["down", "--timeout", "2"] if args.remove_containers else ["stop"])])

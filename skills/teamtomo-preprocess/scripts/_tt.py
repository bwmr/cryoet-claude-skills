"""Locate the teamtomo-workflows checkout for this skill's helpers (stdlib only, python 3.6+).

Order: $TEAMTOMO_REPO (exported by run_shards.sbatch) > TEAMTOMO_REPO in the cryoet-skills config. If neither gives
an existing directory, exit with install instructions (env/install_env.sh) instead of a traceback.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "_lib"))

INSTALL_HINT = ("teamtomo-workflows is not configured. Install it with\n"
                "  bash <skill dir>/env/install_env.sh --dest <software dir>\n"
                "then set TEAMTOMO_REPO and TEAMTOMO_ENV in your cryoet-skills config (the installer prints both lines).")


def repo_path(add_to_syspath=True):
    repo = os.environ.get("TEAMTOMO_REPO", "")
    if not repo:
        try:
            import cryoet_config as cc
            repo = cc.load().get("TEAMTOMO_REPO", "")
        except SystemExit:
            repo = ""
    if not repo or not os.path.isdir(repo):
        sys.exit("cryoet-skills: TEAMTOMO_REPO %r is not a directory.\n%s" % (repo, INSTALL_HINT))
    if add_to_syspath and repo not in sys.path:
        sys.path.insert(0, repo)
    return repo


def validated_ref():
    """First non-comment line of env/VALIDATED_REF (the teamtomo-workflows commit this skill was validated against)."""
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "env", "VALIDATED_REF")
    try:
        return next(l.strip() for l in open(p) if l.strip() and not l.lstrip().startswith("#"))
    except (OSError, StopIteration):
        return ""


def check_commit(repo, quiet=False):
    """Warn (never fail) when the checkout is not the validated commit. Returns (head, validated, matches)."""
    import subprocess
    try:
        head = subprocess.run(["git", "-C", repo, "rev-parse", "HEAD"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              universal_newlines=True).stdout.strip()
    except OSError:
        head = ""
    val = validated_ref(); ok = bool(head and val) and (head.startswith(val) or val.startswith(head))
    if not quiet:
        if ok:
            print("teamtomo-workflows %s = the validated commit" % head[:7])
        else:
            print("WARNING: teamtomo-workflows checkout %s is not the commit this skill was validated against (%s).\n"
                  "  It may still work, but results and the skill's workarounds (batch_usetilt.py) are untested on it.\n"
                  "  To use the validated one: git -C %s checkout %s  (and rebuild the env if requirements.txt differs)"
                  % (head[:7] or "?", val[:7] or "?", repo, val[:7]))
    return head, val, ok


if __name__ == "__main__" and "--check" in sys.argv:
    check_commit(repo_path(add_to_syspath=False))

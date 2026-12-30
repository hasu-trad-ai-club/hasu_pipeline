"""Lossless recipe extraction and rebinding for the native two-pass SV3 dialogue graphs."""
import argparse
import json
from pathlib import Path
import re

from h3_dialogue import name_ok, native
from h3_motion import template
from h3_sequence import read, require


def make_graph(recipe):
    """Use an audio-only base, a single timed key or an ordered set of scene keys."""
    pics = recipe["pictures"]
    keys = recipe["keys"]
    n, seed = recipe["frames"], recipe["seed"]
    prefix = recipe["prefix"]
    require(type(seed) is int and 0 <= seed < 2**64 - 1, "invalid seed")
    require(1 <= len(pics) <= 4 and len(set(pics)) == len(pics), "one to four different pictures")
    require(len(keys) <= 3, "at most three timed images in this template")
    require(re.fullmatch(r"[\w-]+(?:/[\w-]+)*", prefix), "invalid output prefix")
    g = template()
    g["7"]["inputs"]["file"] = name_ok(recipe["guide"])
    g["51"]["inputs"]["audio"] = name_ok(recipe["audio"])
    g["12"]["inputs"]["noise_seed"] = seed
    g["87"]["inputs"]["noise_seed"] = seed + 1
    g["17"]["inputs"]["filename_prefix"] = prefix
    g["91"]["inputs"]["filename_prefix"] = prefix + "_hi"
    cfg = g["9"]["inputs"]
    cfg.update(length=n, prompt=recipe["prompt"])
    for i in range(2):
        del cfg[f"ref_images.ref_image_{i}"]
        del g[str(30 + i)]

    def image(node, filename):
        g[node] = dict(class_type="LoadImage", inputs={"image": name_ok(filename)})
        return [node, 0]

    for i, file in enumerate(pics):
        cfg[f"ref_images.ref_image_{i}"] = image(str(30 + i), file)

    low = high = "52"
    for i, key in enumerate(keys):
        time = key["frame"]
        require(type(time) is int and 0 <= time < n, "bad key time")
        pic = image(("39", "45", "46")[i], key["file"])
        new_low = ("53", "54", "55")[i]
        new_high = ("84", "94", "95")[i]
        if i == time == 0:
            new_low = "52"
            g["52"]["inputs"].update(image=pic, vae=["5", 0])
            hi = dict(g["52"]["inputs"], latent=["81", 0])
        else:
            base = dict(image=pic, vae=["5", 0], frame_idx=time)
            lo = dict(base, latent=["9", 1], positive=[low, 0])
            hi = dict(base, latent=["81", 0], positive=[high, 0])
            g[new_low] = dict(class_type="MiniMaxH3AddGuide", inputs=lo)
        g[new_high] = dict(class_type="MiniMaxH3AddGuide", inputs=hi)
        low, high = new_low, new_high
    g["13"]["inputs"]["conditioning"] = [low, 0]
    g["85"]["inputs"]["conditioning"] = [high, 0]
    native(g, n)
    return g


def extract(g):
    """Fail rather than silently discarding unsupported edits to the source graph."""
    require("9" in g and "40" not in g, "Director requires its own timeline")
    conf = g["9"]["inputs"]
    _, keys = native(g, conf["length"])
    count = sum(k.startswith("ref_images.") for k in conf)
    pics = [g[conf[f"ref_images.ref_image_{i}"][0]]["inputs"]["image"] for i in range(count)]
    recipe = dict(pictures=pics, guide=g["7"]["inputs"]["file"],
                  audio=g["51"]["inputs"]["audio"], prompt=conf["prompt"],
                  seed=g["12"]["inputs"]["noise_seed"], frames=conf["length"],
                  prefix=g["17"]["inputs"]["filename_prefix"],
                  keys=[dict(frame=t, file=f) for t, f in keys])
    rebuilt = make_graph(recipe)
    diff = sorted(k for k in set(g) | set(rebuilt) if g.get(k) != rebuilt.get(k))
    require(not diff, f"non-template edits at nodes {diff}")
    return recipe


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=["extract", "build"])
    cli.add_argument("source", type=Path)
    cli.add_argument("--output", type=Path, required=True, help="must not exist")
    args = cli.parse_args()
    try:
        value = read(args.source)
        result = extract(value) if args.action == "extract" else make_graph(value)
        with args.output.open("x", encoding="utf-8", newline="\n") as out:
            json.dump(result, out, indent=2, ensure_ascii=False)
            out.write("\n")
    except (OSError, ValueError, TypeError, KeyError, IndexError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()

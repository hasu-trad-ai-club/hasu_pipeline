"""Audit a native/Director dialogue handoff offline. No server, weights or media required."""
import argparse
import json
import math
from pathlib import Path
import re

from h3_sequence import digest, read, require, verify as verify_sequence


def hashed(path, expected):
    require(digest(path) == expected, f"changed: {path}")
    return read(path)


def name_ok(filename):
    require(isinstance(filename, str) and re.fullmatch(r"[\w-]+(?:\.[\w-]+)*", filename),
            f"not a flat file name: {filename}")
    return filename


def canvas(graph, ui):
    """Compare every edge, including the source slot. Widgets depend on frontend version."""
    types = {str(n["id"]): n["type"] for n in ui["nodes"]}
    require(len(types) == len(ui["nodes"]) and
            types == {k: n["class_type"] for k, n in graph.items()}, "UI node mismatch")
    edges = {v[0]: v for v in ui["links"]}
    actual = {}
    for node in ui["nodes"]:
        key = str(node["id"])
        for i, field in enumerate(node.get("inputs", [])):
            if field.get("link") is None:
                continue
            edge = edges[field["link"]]
            require(edge[3:5] == [node["id"], i], "wrong UI destination")
            actual[key, field["name"]] = [str(edge[1]), edge[2]]
        mirror = node.get("widgets_values_named", {})
        for key2, v in graph[key]["inputs"].items():
            if isinstance(v, list) or key2 not in mirror:
                continue
            if (key, key2) == ("40", "ref_max_size"):
                require(mirror[key2] in (v, 1024), "reference canvas size")
            elif (key, key2) == ("41", "aspect_ratio"):
                require(mirror[key2] in (v, "自定义"), "unrecognized UI aspect preset")
            else:
                require(mirror[key2] == v, f"UI value {key}.{key2} differs")
    expected = {(k, arg): value for k, n in graph.items()
                for arg, value in n["inputs"].items() if isinstance(value, list)}
    require(actual == expected and len(edges) == len(actual) == len(ui["links"]),
            "UI connections differ from the submitted API graph")


def refs(prompt, counts):
    found = re.findall(r"<(Picture|Video|Audio) (\d+)>", prompt)
    for tag, count in zip(["Picture", "Video", "Audio"], counts):
        ids = {int(n) for k, n in found if k == tag}
        if tag == "Audio" and not ids:  # An insert may carry off-screen sound.
            continue
        require(ids == set(range(1, count + 1)), f"bad {tag} prompt mapping")


def model_frames(n):
    require(type(n) is int and 5 <= n <= 362 and (n - 5) % 17 == 0, f"invalid 5+17k: {n}")


def key_chain(g, start, latent):
    """Read the ordered image keys from the conditioning chain, not numeric node order."""
    keys, seen = [], set()
    link = g[start]["inputs"]["conditioning"]
    while link != ["9", 0]:
        k, slot = link
        require(slot == 0 and k not in seen and g[k]["class_type"] == "MiniMaxH3AddGuide",
                f"broken AddGuide chain at {k}")
        seen.add(k)
        v = g[k]["inputs"]
        if "image" in v:
            require(v["latent"] == latent and v["vae"] == ["5", 0], "wrong key canvas")
            keys.append((v["frame_idx"], g[v["image"][0]]["inputs"]["image"]))
        link = v["positive"]
    return keys[::-1]


def native(g, n):
    model_frames(n)
    cfg = g["9"]["inputs"]
    require((cfg["length"], cfg["width"], cfg["height"]) == (n, 1024, 576), "first pass")
    up = g["81"]["inputs"]
    require((up["width"], up["height"], up["samples"]) == (1536, 864, ["14", 0])
            and g["88"]["inputs"]["latent_image"] == ["81", 0], "latent upscale")
    require(g["52"]["inputs"]["audio"] == ["51", 0], "PCM guide")
    require(g["87"]["inputs"]["noise_seed"] == g["12"]["inputs"]["noise_seed"] + 1,
            "refine seed")
    expected = {k for k in cfg if k.startswith("ref_images.")}
    require(expected == {f"ref_images.ref_image_{j}" for j in range(len(expected))}
            and cfg["ref_videos.ref_video_0"] == ["8", 0], "numbering of references")
    refs(cfg["prompt"], (len(expected), 1, 0))
    first = key_chain(g, "13", ["9", 1])
    high = key_chain(g, "85", ["81", 0])
    require(first == high, "timed keys differ between passes")
    times = [v[0] for v in first]
    require(times == sorted(set(times)) and all(0 <= t < n for t in times), "key times")
    loaders = {"LoadImage": "image", "LoadAudio": "audio", "LoadVideo": "file"}
    files = {z["inputs"][loaders[z["class_type"]]] for z in g.values()
             if z["class_type"] in loaders}
    return files, first


def director(g, tl, parts):
    v = g["40"]["inputs"]
    ref = g["41"]["inputs"]
    require(json.loads(v["timeline_data"]) == tl and v["refine"] == ["41", 0],
            "embedded timeline or refine link")
    require((v["width"], v["height"], v["frame_rate"]) == (1024, 576, 24)
            and (ref["width"], ref["height"], ref["sigmas"]) == (1536, 864, ["86", 0]),
            "Director format")
    output = tl["output"]
    require(output["continuityEnabled"] and output["continuityMode"] == "guide"
            and output["continuityOverlapFrames"] == 5 and not output["continuityKeepTail"],
            "expected 5-frame AV guide")
    pos, files = 0, set()
    require(len(parts) == len(tl["segments"]) == 2, "expected a linked pair")
    for i, (p, s) in enumerate(zip(parts, tl["segments"])):
        n = s["frameCount"]
        model_frames(n)
        require(s["id"] == p["c"] and s["start"] == p["start"] == pos and
                n == p["n"] == s["length"] and s["end"] == pos + n, "segment bounds")
        require(s["continuityFromPrev"] == p["link"] == bool(i)
                and s["asaLead"] == p["head"] == 17 * i, "continuity / lead mismatch")
        counts = []
        for src, field in (("refs", "imageFile"), ("refVideos", "videoFile"),
                           ("refAudios", "audioFile")):
            counts.append(len(s[src]))
            for j, item in enumerate(s[src]):
                require(j == item["index"] and item[field] == item["fileName"]
                        and not item.get("subfolder"), f"bad {src} index")
                files.add(name_ok(item[field]))
        require(counts[1:] == [1, 1] and s["refVideos"][0]["sourceFrameCount"] == n
                and math.isclose(s["refAudios"][0]["durationSec"] * 24, n), "AV guide lengths")
        refs(s["prompt"], counts)
        pos += n
    require(pos == v["total_frames"] == tl["totalFrames"], "Director total")
    return files


def selected_range(s, choice, shot, take):
    """All offsets are in output material frames. The AV overlap has already been removed."""
    start = take["start"] + take.get("head", 0) + s["trim"] + choice["offset"]
    count = s["out"] - s["in"]
    require(0 < count == shot["frames"] and shot["first"] == start, "wrong trim or handle")
    require(take["start"] <= start and start + count <= take["start"] + take["n"],
            "selection crosses a segment boundary")
    return count


def audit(root, media=None):
    """Check the linked-shot exchange structure. Assets may be in a separate local root."""
    p = root / "production"
    index = read(p / "index.json")
    receipts = read(p / "checks/graphs.json")
    jobs = index["jobs"]
    require(set(jobs) == set(receipts) == set(index["deps"]), "incomplete job ledger")
    shots, all_files, keys, parents = {}, {}, {}, set()
    handoffs = index["handoffs"]
    for unit, kind in jobs.items():
        name_ok(unit)
        proof = receipts[unit]
        g = hashed(p / "plans" / (unit + ".api.json"), proof["plan"])
        canvas(g, hashed(root / "workflows" / (unit + ".json"), proof["ui"]))
        refs_by_name = read(p / "plans" / (unit + ".refs.json"))
        info = read(p / (unit + ".take.json"))
        parts = info["shots"]
        require(proof["rendered"] and len(refs_by_name) == proof["assets"], unit)
        require([float(x) for x in g["86"]["inputs"]["sigmas"].split(",")]
                == [0.28, 0.13, 0.0], f"{unit}: refine schedule")
        if kind == "Director":
            files = director(g, read(p / "plans" / (unit + ".timeline.json")), parts)
            keys[unit] = []
        else:
            require(kind == "Ref2VA" and len(parts) == 1, f"{unit}: unexpected unit")
            files, keys[unit] = native(g, parts[0]["n"])
        require(files == set(refs_by_name), f"{unit}: reference set")
        deps = []
        for f, h in refs_by_name.items():
            name_ok(f)
            require(index["refs"][f] == h and re.fullmatch("[a-f0-9]{64}", h), f)
            all_files[f] = h
            if f in handoffs:
                a = handoffs[f]
                parent = a["director"]
                require(parent in shots and a["sha256"] == h and a["file"] == f,
                        f"{unit}: dependency order / stale output {f}")
                src = next(t for t in shots[parent]["takes"] if t["source"] == a["source"])
                require(src["sha256"] == a["src_sha256"], f"source changed: {f}")
                part = next(t for t in shots[parent]["shots"] if t["c"] == a["cut"])
                used = [a["frame"]] if "frame" in a else a["indices"]
                require(used and part["start"] <= min(used)
                        and max(used) < part["start"] + part["n"], f"handoff time: {f}")
                deps.append(parent)
                parents.add(f)
        require(deps == index["deps"][unit], f"{unit}: dependency list")
        require(len(info["takes"]) == 2, f"{unit}: missing first or second pass")
        for take, suffix, size in zip(info["takes"], [".mp4", "_hi.mp4"],
                                      [(1024, 576), (1536, 864)]):
            stream = take["stream"]
            require(take["source"] == unit + suffix and
                    (stream["width"], stream["height"]) == size and
                    stream["avg_frame_rate"] == "24/1" and
                    int(stream["nb_frames"]) == sum(x["n"] for x in parts), f"take: {unit}")
        shots[unit] = info
    require(all_files == index["refs"] and set(handoffs) == parents, "unused input or handoff")
    seq = read(p / "sequence.json")
    choice = read(p / "selection.json")
    doc = read(p / "Asa_R02.json")
    require([f["c"] for f in doc["shots"]] == list(seq) == list(choice), "edit order")
    start, offset = doc["absolute_start"], 0
    for row in doc["shots"]:
        c, unit = row["c"], row["name"]
        s = seq[c]
        take = next(t for t in shots[unit]["shots"] if t["c"] == c)
        require(s["in"] == start + offset and row["frame"] == offset, f"{c}: gap")
        require(choice[c]["unit"] == unit and s["frames"] + take.get("head", 0) == take["n"]
                and row["take"] == shots[unit]["takes"][choice[c].get("pass", 2) - 1]["sha256"],
                f"{c}: wrong unit")
        offset += selected_range(s, choice[c], row, take)
    require(doc["fps"] == 24 and doc["frames"] == offset == doc["absolute_end"] - start
            and doc["duration"] == offset / 24, "cut duration")
    if media:
        for f, h in all_files.items():
            require(digest(media / "input" / f) == h, f"input: {f}")
        for row in doc["shots"]:
            unit = row["name"]
            take = shots[unit]["takes"][choice[row["c"]].get("pass", 2) - 1]
            require(digest(media / "rushes" / name_ok(take["source"])) == row["take"], unit)
    return dict(shots=len(seq), frames=offset, jobs=len(jobs), inputs=len(all_files),
                director_pairs=sum(t == "Director" for t in jobs.values()),
                handoffs=len(parents), three_key_units=[n for n, v in keys.items() if len(v) == 3],
                media_checked=bool(media))


def previous(root):
    """Verify historical SV3 and R01 ledgers without requiring the raw audio/video."""
    sv = root / "SV3"
    early = verify_sequence(sv, check_media=False)
    done = read(sv / "production/completed.json")
    for c, x in done.items():
        hashed(sv / "production" / (name_ok(c) + "_dual.api.json"), x["execution_sha256"])
    r1 = root / "R01"
    old = read(r1 / "production/selected.json")
    targets = read(r1 / "production/canvases.json")["records"]
    inputs = {}
    cursor = 0
    for row, item in zip(old["shots"], targets, strict=True):
        c = name_ok(row["id"])
        require(item["id"] == c and item["api"] == row["graph"] and
                item["api_sha256"] == row["graph_sha256"] and row["first"] == cursor,
                f"R01 shot {c}")
        graph = hashed(r1 / "production" / (name_ok(item["name"]) + ".api.json"),
                       row["graph_sha256"])
        canvas(graph, hashed(r1 / "workflows" / (c + ".ui.json"), item["canvas_sha256"]))
        n = graph["9"]["inputs"]["length"]
        model_frames(n)
        require(0 < row["end"] - cursor <= n - row["trim"] and row["trim"] >= 0, c)
        inputs.update(row["input_hashes"])
        cursor = row["end"]
    require(old["frames"] == cursor == early["frames"] and
            inputs == read(r1 / "production/selected_inputs.json"), "historical edit")
    return dict(planned=early["shots"], rendered=early["ready"], r01_shots=len(targets),
                r01_inputs=len(inputs), plan_execution_differences=[
                    n for n, v in done.items() if v["plan_sha256"] != v["execution_sha256"]])


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path, help="R02 metadata root in the episode repository")
    cli.add_argument("--media", type=Path, help="Local project or extracted exchange root")
    cli.add_argument("--history", action="store_true", help="Check sibling SV3 and R01 ledgers")
    args = cli.parse_args()
    try:
        result = audit(args.directory, args.media)
        if args.history:
            result["history"] = previous(args.directory.parent)
        print(json.dumps(result, indent=2))
    except (ValueError, OSError, KeyError, TypeError, StopIteration, IndexError) as exc:
        cli.error(f"invalid dialogue handoff: {exc}")


if __name__ == "__main__":
    main()

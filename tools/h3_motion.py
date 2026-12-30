"""Bind or audit a two-picture, one-pencil-movie, audio-guided SV3 shot. No network or job submission."""
import argparse
import json
import math
from pathlib import Path
import re
import wave

import h3_sequence as sequence


BASE = Path(__file__).resolve().parents[1]
PROFILE = BASE / "profiles/h3-sv3-motion.json"
require = sequence.require


def template():
    p = sequence.read(PROFILE)
    g = sequence.read(PROFILE.parent / p["template"])
    require(p["id"] == "h3-sv3-motion/1", "profile not supported")
    for key, node, field in [
        ("model", "1", "unet_name"), ("text_encoder", "4", "clip_name"),
        ("video_vae", "5", "vae_name"), ("audio_vae", "6", "vae_name"),
        ("lora", "18", "lora_name"), ("strength", "18", "strength_model"),
        ("sampler", "10", "sampler_name"), ("scheduler", "11", "scheduler"),
        ("steps", "11", "steps")]:
        require(g[node]["inputs"][field] == p[key], "profile mismatch: " + key)
    for node, key in [("9", p["size"]), ("81", p["refine"]["size"])]:
        require([g[node]["inputs"][tag] for tag in ["width", "height"]] == key,
                "profile mismatch: resolution")
    require(g["80"]["inputs"]["model_name"] == p["refine"]["upscaler"], "upscaler mismatch")
    require([float(v) for v in g["86"]["inputs"]["sigmas"].split(",")] ==
            p["refine"]["sigmas"], "profile mismatch: sigmas")
    require(all(g[k]["inputs"]["fps"] == 24 for k in ("16", "90")), "output rate mismatch")
    require(g["52"]["inputs"] == dict(positive=["9", 0], latent=["9", 1], frame_idx=0,
                                     audio=["51", 0], audio_vae=["6", 0]), "expected audio-only guide")
    return g


def timing(duration):
    """Return the shortest valid model count and centred head handle for an edit duration in frames."""
    require(type(duration) is int and 1 <= duration <= 362, "invalid shot duration")
    frames = max(5, 5 + 17 * math.ceil((duration - 5) / 17))
    return frames, (frames - duration) // 2


def build(*, pictures, guide, audio, prompt, frames, seed, prefix):
    require(type(seed) is int and 0 <= seed < (1 << 64) - 1, "seed out of range")
    require(type(frames) is int and timing(frames)[0] == frames, "expected 5+17k frames")
    require(len(pictures) == 2 and pictures[0] != pictures[1], "two independent pictures required")
    for name in [*pictures, guide, audio]:
        require(name and not re.search(r'[/\\:\x00-\x1f]', name) and name not in (".", ".."),
                "expected a single input filename")
    require(re.fullmatch(r'[\w-]+(?:/[\w-]+)*', prefix), "unsafe filename prefix")
    tags = re.findall(r'<(Picture|Video|Audio) (\d+)>', prompt)
    require(sorted(tags) == [("Picture", "1"), ("Picture", "2"), ("Video", "1")],
            "expected one each of Picture 1, Picture 2, Video 1")
    g = template()
    for k, ref in zip(["30", "31"], pictures):
        g[k]["inputs"]["image"] = ref
    g["7"]["inputs"]["file"] = guide
    g["51"]["inputs"]["audio"] = audio
    g["9"]["inputs"].update(length=frames, prompt=prompt)
    g["12"]["inputs"]["noise_seed"] = seed
    g["87"]["inputs"]["noise_seed"] = seed + 1
    g["17"]["inputs"]["filename_prefix"] = prefix
    g["91"]["inputs"]["filename_prefix"] = prefix + "_hi"
    return g


def verify(graph, directory=None):
    def value(node, key):
        return graph[node]["inputs"][key]
    spec = dict(pictures=[value("30", "image"), value("31", "image")],
                guide=value("7", "file"), audio=value("51", "audio"),
                prompt=value("9", "prompt"), frames=value("9", "length"),
                seed=value("12", "noise_seed"), prefix=value("17", "filename_prefix"))
    expected = build(**spec)
    errors = sorted(k for k in graph.keys() | expected.keys() if graph.get(k) != expected.get(k))
    require(not errors, f"motion template mismatch at nodes {errors}")
    if directory is not None:
        for name in spec["pictures"]:
            require((directory / name).is_file(), "missing reference " + name)
        sequence.probe(directory / spec["guide"], spec["frames"])
        with wave.open(str(directory / spec["audio"])) as f:
            require((f.getframerate(), f.getnchannels(), f.getsampwidth(), f.getnframes()) ==
                    (48000, 2, 2, spec["frames"] * 2000), "expected 48 kHz stereo PCM matching guide")
    return spec


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["build", "verify"])
    parser.add_argument("input", type=Path)
    parser.add_argument("--assets", type=Path)
    parser.add_argument("--output", type=Path, help="Write a new file only")
    args = parser.parse_args()
    source = sequence.read(args.input)
    graph = build(**source) if args.action == "build" else source
    spec = verify(graph, args.assets)
    data = graph if args.action == "build" else spec
    text = json.dumps(data, ensure_ascii=False, indent=2)
    if args.output:
        with args.output.open("x", encoding="utf-8") as f:
            f.write(text + "\n")
    else:
        print(text)


if __name__ == "__main__":
    main()

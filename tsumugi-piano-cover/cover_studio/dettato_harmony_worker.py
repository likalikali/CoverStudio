"""Run only the shared MIDI chord/key model in its own runtime (cwd = model repo)."""

import inspect
import json
import sys
from pathlib import Path


def main(source: str, annotation: str, output: str, device: str) -> None:
    sys.path.insert(0, str(Path.cwd()))
    from instrument_agnostic_amt.beat_chord.cli.infer import predict_beat_chord_for_midi

    kwargs = {}
    if "beat_grid" in inspect.signature(predict_beat_chord_for_midi).parameters:
        from instrument_agnostic_amt.beat_chord.sheetsage import sheetsage_beats_to_beat_grid

        data = json.loads(Path(annotation).read_text(encoding="utf-8"))
        if len(data["beats"]) >= 2 and data["downbeats"] and data["bars"]:
            kwargs["beat_grid"] = sheetsage_beats_to_beat_grid(data, data["duration"])
    predict_beat_chord_for_midi(source, output, device=device, disable_tqdm=True, **kwargs)


if __name__ == "__main__":
    main(*sys.argv[1:])

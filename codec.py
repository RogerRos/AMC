"""AMC Codec CLI - encode/decode composition parameters.

Usage:
    python codec.py encode <seed> [key] [duration] [time_sig] [character] [tempo]
    python codec.py decode <code>

Examples:
    python codec.py encode deity Am 75 3/4 dramatic 88
    python codec.py decode deity.bxe7x
    python codec.py encode void Am 75
    python codec.py encode river C 60 4/4 virtuosic 128
"""

import sys

from amc.codec import encode, decode


def _usage():
    print(__doc__.strip())
    sys.exit(1)


def main():
    args = sys.argv[1:]
    if len(args) < 2:
        _usage()

    command = args[0]

    if command == "encode":
        seed = args[1]
        key = args[2] if len(args) > 2 else "C"
        duration = int(args[3]) if len(args) > 3 else 60
        time_sig = args[4] if len(args) > 4 else None
        if time_sig == "none":
            time_sig = None
        character = args[5] if len(args) > 5 else None
        if character == "none":
            character = None
        tempo = int(args[6]) if len(args) > 6 else None

        result = encode(seed, key, duration, time_sig, character, tempo)
        print(result)

    elif command == "decode":
        code = args[1]
        params = decode(code)
        print(f"  seed:      {params['seed']}")
        print(f"  key:       {params['key']}")
        print(f"  duration:  {params['duration']}s")
        print(f"  time_sig:  {params['time_sig'] or '(seed decides)'}")
        print(f"  character: {params['character'] or '(seed decides)'}")
        print(f"  tempo:     {params['tempo'] or '(seed decides)'}")

    else:
        _usage()


if __name__ == "__main__":
    main()

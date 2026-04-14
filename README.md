# M6 At Home

**Status: Alpha — works for the author's workflow, not yet validated across diverse setups. Always review combined output before running on a machine.**

---

Fusion 360's free tier won't post a multi-tool program. Every operation has to be posted as a separate file and run one at a time. It also replaces every `G0` rapid with a high-feedrate `G1`, so your machine crawls through air moves instead of using rapid traverse.

My Mini Mill has an automatic tool changer. It rapids at full traverse speed. Fusion Free knows this and does it anyway — it refuses to use either capability in the posted G-code. Restricting advanced toolpaths or multi-axis machining behind a paywall makes sense. Restricting rapids and tool changes on hardware that already supports them natively, at $85 a month, does not.

M6 At Home fixes both. It combines your separate `.nc` files into one program with proper M6 tool changes, correct tool and offset numbering, and restored G0 rapids.

---

## The problem in detail

Fusion 360 Free enforces two limitations on posted G-code:

1. **No multi-tool programs** — each operation must be posted as a separate `.nc` file.
2. **No true rapids** — `G0` rapid moves are replaced with `G1` at a high feedrate (e.g., `G1 F650.` instead of `G0`).

This means you end up with multiple files that must be run one at a time with manual tool changes between them, and your machine never moves at full rapid speed.

## What this script does

- Combines any number of `.nc` files into a single program with proper `M6` tool changes
- Assigns correct tool numbers (`T1`, `T2`, etc.) and matching `H` length offsets
- Restores true `G0` rapid moves from Fusion's high-feed `G1` substitutions
- Strips duplicate program headers/footers and merges into one clean program
- Inserts safe `G53 G0 Z0.` retracts between every tool change
- Preserves coolant commands per operation (flood `M8`, mist `M59`, etc.)
- Renumbers all N-lines sequentially
- Lists all tools at the top of the output file as comments
- Works with files of any length (drilling, contouring, 3D surfacing, etc.)

## Important caveats

**This is alpha software.** It works reliably for the author's workflow on a Haas Mini Mill with NGC, but has not been tested across a range of machines, post versions, or operation types.

**Post processor compatibility is strict.** This tool only works with the **Haas Next Generation Control** post processor (`haas next generation.cps`) in Fusion 360. The parser relies on specific header/footer structure and the `(Using high feed G1 F___ instead of G0.)` comment format that the Haas NGC post produces. Other posts — Fanuc, Mazak, Haas Classic, Haas Mill/Turn — will not work correctly.

**Always review the combined output before running it on a machine.** Use [ncviewer.com](https://ncviewer.com) to visualize the toolpaths and verify tool changes, retracts, and rapids look correct before loading it on the control.

## Dependencies

- Python 3.6+ (uses f-strings)
- No third-party packages — only Python standard library (`sys`, `re`, `os`)

## Installation

**Option A — run directly:**

Place `M6AtHome.py` in your NC Programs folder and call it with `python3`.

**Option B — install with pip:**

```
pip install .
```

This makes `m6athome` available as a command anywhere on your system.

## Usage

Place the script (or install it) and point it at your posted `.nc` files.

### Basic

```
python3 M6AtHome.py 1001.nc=T1 1002.nc=T2
```

This produces `combined.nc` with `T1` for the first operation and `T2` for the second.

### Custom output file and program number

```
python3 M6AtHome.py 1001.nc=T1 1002.nc=T2 1003.nc=T3 -o my_part.nc -p O09001
```

### Disable rapid restoration

If you want to keep the high-feed `G1` moves as-is (e.g., for a dry run at reduced speed):

```
python3 M6AtHome.py 1001.nc=T1 1002.nc=T2 --no-rapids
```

### Help

```
python3 M6AtHome.py -h
```

## Arguments

| Argument | Description | Default |
|---|---|---|
| `file=tool` | Input file and tool number pair. Specify as many as needed, in order. | *(required)* |
| `-o`, `--output` | Output filename | `combined.nc` |
| `-p`, `--program` | Program number (e.g., `O01001`) | `O01001` |
| `--no-rapids` | Keep high-feed G1 moves instead of restoring G0 rapids | rapids restored |
| `-h`, `--help` | Show help message | |

## File order matters

Input files are combined in the order you specify them. The first file listed becomes the first operation, the second becomes the second operation after a tool change, and so on. Match the order to your machining sequence (e.g., spot drill before drill before tap).

## Constraints and limitations

- **Single work offset only** — if your operations use different work offsets (`G54`, `G55`, etc.), the script preserves them per operation, but verify the output is correct.
- **No sub-program support** — operations posted using sub-program calls (`M97`/`M98`) will not be handled correctly. Standard inline G-code operations work fine.
- **No cutter compensation merging** — `G41`/`G42` cutter compensation is preserved as-is within each operation but is not validated across tool changes.
- **All files must use the same unit system** — do not mix inch (`G20`) and metric (`G21`) files.
- **Rapid restoration relies on the Fusion comment** — the script reads the `(Using high feed G1 F___ instead of G0.)` comment to identify which feedrate to convert. If this comment is missing or edited, rapids will not be restored for that file.
- **Tool numbers are user-assigned** — the script does not know what tools are in your carousel. You must specify the correct tool number for each file to match your machine setup.

## Example

Given two files posted from Fusion 360 Free:

- `1001.nc` — spot drill operation
- `1002.nc` — drill operation

```
python3 M6AtHome.py 1001.nc=T1 1002.nc=T2 -o part.nc
```

Output:

```
  1001.nc: restored G0 rapids (was G1 F196.85)
  1002.nc: restored G0 rapids (was G1 F650.)
Combined 2 operations into: /path/to/part.nc
Program: O01001
  1001.nc -> T1
  1002.nc -> T2
```

The resulting `part.nc` contains both operations with a `T2 M6` tool change between them, correct `H1`/`H2` offsets, and true `G0` rapids restored.

## Compatibility

### Post processor

This script parses output from the **HAAS - Next Generation Control** post processor (`haas next generation.cps`) in Autodesk Fusion 360. It expects each input `.nc` file to have the standard Fusion 360 Haas NGC structure:

```
%
O01001
(Using high feed G1 F650. instead of G0.)
(T0 D=0.201 CR=0. TAPER=118deg - ZMIN=-0.3929 - drill)
N10 G90 G94 G17
N15 G20
N20 G53 G0 Z0.
...
N125 M30
%
```

Other Haas post variants (Haas Classic, Haas Mill/Turn) may work but have not been tested. Non-Haas post processors are not supported.

### Machine

Tested against output intended for Haas mills with the Next Generation Control (NGC). The generated G-code uses standard Haas conventions:

- `G53` machine coordinate retracts
- `G43 H__` tool length compensation
- `T__ M6` tool changes
- Standard coolant codes (`M7`, `M8`, `M9`, `M59`, `M69`)

### Units

The script preserves whatever unit system (`G20` inch / `G21` metric) is in the source files. All input files must use the same unit system — no unit conversion is performed.

## License

MIT

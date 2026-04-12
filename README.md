# M6 At Home

A command-line tool that combines multiple G-code files into a single program with proper tool changes. Built as a workaround for Fusion 360 Personal (free) edition, which does not allow multiple tools in a single program.

## Problem

Fusion 360 Personal edition enforces two limitations on posted G-code:

1. **No tool changes** — each operation must be posted as a separate `.nc` file with tool number forced to `T0`.
2. **No true rapids** — `G0` rapid moves are replaced with `G1` at a high feedrate (e.g., `G1 F650.` instead of `G0`).

This means you end up with multiple files that must be run one at a time with manual tool changes between them, and your machine never moves at full rapid speed.

## What This Script Does

- Combines any number of `.nc` files into a single program with proper `M6` tool changes
- Assigns correct tool numbers (`T1`, `T2`, etc.) and matching `H` length offsets
- Restores true `G0` rapid moves from Fusion's high-feed `G1` substitutions
- Strips duplicate program headers/footers and merges into one clean program
- Inserts safe `G53 G0 Z0.` retracts between every tool change
- Preserves coolant commands per operation (flood `M8`, mist `M59`, etc.)
- Renumbers all N-lines sequentially
- Lists all tools at the top of the output file as comments
- Works with files of any length (drilling, contouring, 3D surfacing, etc.)

## Dependencies

- **Python 3.6+** (uses f-strings)
- No third-party packages — only Python standard library (`sys`, `re`, `os`)

## Compatibility

### Post Processor

This script is designed to parse output from the **HAAS - Next Generation Control** post processor (`haas next generation.cps`) included with Autodesk Fusion 360. It relies on the specific structure and comments that this post produces.

It expects each input `.nc` file to have the standard Fusion 360 Haas post structure:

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

Other Haas post variants (Haas Classic, Haas Mill/Turn) may work but have not been tested.

**Non-Haas post processors are not supported** — the header/footer parsing, coolant detection, and rapid restoration logic are all specific to the Haas post output format.

### Machine

Tested against output intended for Haas mills with the Next Generation Control (NGC). The generated G-code uses standard Haas conventions:

- `G53` machine coordinate retracts
- `G43 H__` tool length compensation
- `T__ M6` tool changes
- Standard coolant codes (`M7`, `M8`, `M9`, `M59`, `M69`)

### Units

The script preserves whatever unit system (`G20` inch / `G21` metric) is in the source files. All input files should use the same unit system — the script does not convert between inch and metric.

## Usage

Place the script in the same directory as your posted `.nc` files (e.g., your Fusion 360 NC Programs folder).

### Basic

```
python M6AtHome.py 1001.nc=T1 1002.nc=T2
```

This produces `combined.nc` with `T1` for the first operation and `T2` for the second.

### Custom Output File and Program Number

```
python M6AtHome.py 1001.nc=T1 1002.nc=T2 1003.nc=T3 -o my_part.nc -p O09001
```

### Disable Rapid Restoration

If you want to keep the high-feed `G1` moves as-is (e.g., for testing at reduced speed):

```
python M6AtHome.py 1001.nc=T1 1002.nc=T2 --no-rapids
```

### Help

```
python M6AtHome.py -h
```

## Arguments

| Argument | Description | Default |
|---|---|---|
| `file=tool` | Input file and tool number pair. Specify as many as needed, in order. | *(required)* |
| `-o`, `--output` | Output filename | `combined.nc` |
| `-p`, `--program` | Program number (e.g., `O01001`) | `O01001` |
| `--no-rapids` | Keep high-feed G1 moves instead of restoring G0 rapids | rapids restored |
| `-h`, `--help` | Show help message | |

## File Order Matters

Input files are combined in the order you specify them. The first file listed becomes the first operation, the second file becomes the second operation after a tool change, and so on. Make sure the order matches your machining sequence (e.g., spot drill before drill before tap).

## Constraints and Limitations

- **Single work offset only** — if your operations use different work offsets (`G54`, `G55`, etc.), the script preserves them per operation, but you should verify the output is correct.
- **No sub-program support** — if Fusion posts operations using sub-program calls (`M97`/`M98`), those will not be handled correctly. Standard inline G-code operations work fine.
- **No cutter compensation merging** — `G41`/`G42` cutter compensation is preserved as-is within each operation but is not validated across tool changes.
- **All files must use the same unit system** — do not mix inch (`G20`) and metric (`G21`) files.
- **Rapid restoration relies on the Fusion comment** — the script reads the `(Using high feed G1 F___ instead of G0.)` comment to identify which feedrate to convert. If this comment is missing or manually edited, rapids will not be restored for that file.
- **Tool numbers are user-assigned** — the script does not know what tools are in your carousel. You must specify the correct tool number for each file to match your machine setup.
- **Output should always be reviewed** — this script manipulates G-code that controls a CNC machine. Always review the combined output before running it. Verify tool numbers, offsets, and retracts match your setup.

## Example

Given two files posted from Fusion 360 Free:

**1001.nc** — spot drill operation (posted as T0)
**1002.nc** — drill operation (posted as T0)

```
python M6AtHome.py 1001.nc=T1 1002.nc=T2 -o part.nc
```

Output:
```
  1001.nc: restored G0 rapids (was G1 F196.85)
  1002.nc: restored G0 rapids (was G1 F650.)
Combined 2 operations into: part.nc
Program: O01001
  1001.nc -> T1
  1002.nc -> T2
```

The resulting `part.nc` contains both operations with a `T2 M6` tool change between them, correct `H1`/`H2` offsets, and true `G0` rapids restored.

## License

MIT — use it however you want.

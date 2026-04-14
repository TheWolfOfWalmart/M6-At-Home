"""
G-Code Combiner for Haas (Fusion 360 Free Edition workaround)

Combines multiple .nc files posted separately from Fusion 360 into a single
program with proper tool changes, retracts, and renumbered lines.

Usage:
    python combine_gcode.py 1001.nc=T1 1002.nc=T2 1003.nc=T3
    python combine_gcode.py 1001.nc=T1 1002.nc=T2 -o my_program.nc -p O09001

Arguments:
    file=tool pairs    Each .nc file and its tool number (e.g. 1001.nc=T1)
    -o, --output       Output filename (default: combined.nc)
    -p, --program      Program number (default: O01001)
    --no-rapids        Don't restore G0 rapids (keep high-feed G1 moves as-is)
"""

import sys
import re
import os

def parse_args(argv):
    files = []
    output = "combined.nc"
    program = "O01001"

    restore_rapids = True

    i = 0
    while i < len(argv):
        if argv[i] in ("-o", "--output"):
            output = argv[i + 1]
            i += 2
        elif argv[i] in ("-p", "--program"):
            program = argv[i + 1]
            i += 2
        elif argv[i] == "--no-rapids":
            restore_rapids = False
            i += 1
        elif argv[i] in ("-h", "--help"):
            print(__doc__.strip())
            sys.exit(0)
        elif "=" in argv[i]:
            parts = argv[i].split("=", 1)
            filename = parts[0]
            tool = parts[1].upper()
            if not tool.startswith("T"):
                tool = "T" + tool
            tool_num = tool[1:]
            files.append({"file": filename, "tool": tool, "tool_num": tool_num})
            i += 1
        else:
            print(f"Error: unexpected argument '{argv[i]}'")
            print(f"Expected format: filename.nc=T1")
            sys.exit(1)

    if not files:
        print("Error: no input files specified.")
        print("Usage: python combine_gcode.py 1001.nc=T1 1002.nc=T2")
        sys.exit(1)

    return files, output, program, restore_rapids


def extract_tool_comment(lines):
    """Pull out the (T... - description) comment from the header."""
    for line in lines:
        if re.match(r'^\(T\d+.*\)', line):
            return line
    return None


def extract_body(lines):
    """
    Extract the operation body from a Fusion 360 Haas .nc file.

    Strips:
    - Leading %
    - O-number line
    - Initial G90/G94/G17, G20/G21, G53 G0 Z0 setup lines
    - Trailing M5, coolant off, G53 retracts, M30, %
    - N-line numbers (we renumber later)
    """
    body = []
    skip_patterns_start = [
        r'^%',
        r'^O\d+',
        r'^N\d+\s+G90\s+G94\s+G17',
        r'^N\d+\s+G20',
        r'^N\d+\s+G21',
        r'^N\d+\s+G53\s+G0\s+Z',
        r'^\(Using high feed',
        r'^\(T\d+\s+D=',
    ]
    skip_patterns_end = [
        r'^N\d+\s+M30',
        r'^N\d+\s+M5\b',
        r'^N\d+\s+M9\b',
        r'^N\d+\s+M69\b',
        r'^N\d+\s+G53\s+G0',
        r'^%',
    ]

    # Find the first line that isn't part of the header
    start_idx = 0
    for i, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue
        is_header = False
        for pat in skip_patterns_start:
            if re.match(pat, stripped):
                is_header = True
                break
        if not is_header:
            start_idx = i
            break

    # Find the last line that isn't part of the footer
    end_idx = len(lines) - 1
    for i in range(len(lines) - 1, -1, -1):
        stripped = lines[i].strip()
        if not stripped:
            continue
        is_footer = False
        for pat in skip_patterns_end:
            if re.match(pat, stripped):
                is_footer = True
                break
        if not is_footer:
            end_idx = i
            break

    # Extract body and strip N-numbers
    for i in range(start_idx, end_idx + 1):
        line = lines[i].strip()
        if not line:
            body.append("")
            continue
        # Strip existing N-numbers
        line = re.sub(r'^N\d+\s+', '', line)
        body.append(line)

    return body


def detect_coolant(lines):
    """Detect coolant commands used in the file."""
    coolant_on = []
    coolant_off = []
    for line in lines:
        stripped = line.strip()
        # Remove N-numbers for matching
        stripped = re.sub(r'^N\d+\s+', '', stripped)
        if re.match(r'^M8\b', stripped):
            coolant_on.append("M8")
        elif re.match(r'^M7\b', stripped):
            coolant_on.append("M7")
        elif re.match(r'^M59\b', stripped):
            # Mist with pressure - grab the full command
            coolant_on.append(stripped)
        elif re.match(r'^M9\b', stripped):
            coolant_off.append("M9")
        elif re.match(r'^M69\b', stripped):
            coolant_off.append(stripped)
    return coolant_on, coolant_off


def detect_high_feed(lines):
    """Parse the '(Using high feed G1 F___  instead of G0.)' comment to get the rapid feedrate."""
    for line in lines:
        m = re.match(r'^\(Using high feed G1 F([\d.]+)\s+instead of G0\.\)', line.strip())
        if m:
            return m.group(1)
    return None


def restore_rapids(body_lines, high_feed):
    """
    Convert fake rapids back to real G0 moves.

    Any G1 move at the exact high-feed value becomes G0 with the feedrate removed.
    Also handles modal cases where the high feed was set on a previous line
    and subsequent lines inherit it without an explicit G1 or F code.
    """
    if not high_feed:
        return body_lines

    restored = []
    current_feed_is_rapid = False  # tracks whether the modal feedrate is the rapid substitute

    for line in body_lines:
        # Skip comments
        if line.startswith("(") or line == "":
            restored.append(line)
            continue

        # Check if this line explicitly sets G1 with the high feedrate
        # Matches: G1 ... F196.85 (with the F anywhere on the line)
        has_g1 = re.search(r'\bG1\b', line) is not None
        has_g0 = re.search(r'\bG0\b', line) is not None
        feed_match = re.search(r'\bF([\d.]+)', line)
        has_high_feed = feed_match and feed_match.group(1) == high_feed

        if has_g0:
            # Already a real rapid, leave it alone
            current_feed_is_rapid = False
            restored.append(line)
        elif has_g1 and has_high_feed:
            # Explicit G1 at high feed -> convert to G0, remove F value
            line = re.sub(r'\bG1\b', 'G0', line)
            line = re.sub(r'\s*F[\d.]+', '', line)
            current_feed_is_rapid = True
            restored.append(line)
        elif has_high_feed and not has_g1:
            # Line just sets the high feed (modal G1) -> convert to G0
            line = re.sub(r'\s*F[\d.]+', '', line)
            line = "G0 " + line
            current_feed_is_rapid = True
            restored.append(line)
        elif has_g1 and not has_high_feed:
            # Explicit G1 at a real cutting feed, leave it
            current_feed_is_rapid = False
            restored.append(line)
        elif feed_match and not has_high_feed:
            # New feedrate set that isn't the rapid feed
            current_feed_is_rapid = False
            restored.append(line)
        else:
            # No explicit G code or feedrate - modal behavior
            # If a canned cycle or other G code, leave alone
            if re.search(r'\bG[89]\d\b', line):
                restored.append(line)
            else:
                restored.append(line)

    return restored


def fix_tool_references(body_lines, tool, tool_num):
    """Replace T0/H0 references with the correct tool/offset numbers."""
    fixed = []
    for line in body_lines:
        # Replace T0 M6 with correct tool
        line = re.sub(r'\bT0\s+M6\b', f'{tool} M6', line)
        line = re.sub(r'\bT0\b', tool, line)
        # Replace H0 with correct offset
        line = re.sub(r'\bH0\b', f'H{tool_num}', line)
        fixed.append(line)
    return fixed


def combine(files, output, program, do_restore_rapids=True):
    script_dir = os.path.dirname(os.path.abspath(__file__))

    # Collect all tool comments for the header
    all_tool_comments = []
    all_operations = []

    for entry in files:
        filepath = entry["file"]
        if not os.path.isabs(filepath):
            filepath = os.path.join(script_dir, filepath)

        if not os.path.exists(filepath):
            print(f"Error: file not found: {filepath}")
            sys.exit(1)

        with open(filepath, "r") as f:
            lines = f.readlines()
        lines = [l.rstrip("\n\r") for l in lines]

        # Get tool comment and update tool number in it
        comment = extract_tool_comment(lines)
        if comment:
            # Replace T0 with actual tool number in comment
            updated_comment = re.sub(r'\(T0\b', f'({entry["tool"]}', comment)
            all_tool_comments.append(updated_comment)

        # Detect high-feed rapid substitution
        high_feed = detect_high_feed(lines)

        # Get body
        body = extract_body(lines)
        body = fix_tool_references(body, entry["tool"], entry["tool_num"])

        # Restore true G0 rapids
        if do_restore_rapids and high_feed:
            body = restore_rapids(body, high_feed)
            print(f"  {entry['file']}: restored G0 rapids (was G1 F{high_feed})")

        # Detect coolant
        coolant_on, coolant_off = detect_coolant(lines)

        all_operations.append({
            "entry": entry,
            "body": body,
            "coolant_on": coolant_on,
            "coolant_off": coolant_off,
            "comment": comment,
        })

    # Build combined output
    out = []
    out.append("%")
    out.append(program)

    # Tool list comments
    for tc in all_tool_comments:
        out.append(tc)

    # Initial setup
    n = [10]  # mutable counter in list for closure-like behavior

    def nline(line=""):
        result = f"N{n[0]} {line}" if line else ""
        if line:
            n[0] += 5
        return result

    out.append(nline("G90 G94 G17"))
    out.append(nline("G20"))
    out.append(nline("G53 G0 Z0."))

    for i, op in enumerate(all_operations):
        out.append("")
        # Add operation body
        for line in op["body"]:
            if line == "":
                out.append("")
            elif line.startswith("("):
                out.append(line)
            else:
                out.append(nline(line))

        # After last operation body line, add safe retract and coolant off
        # (unless it's handled in the body already)
        out.append("")

        is_last = (i == len(all_operations) - 1)

        # Coolant off
        for cmd in op["coolant_off"]:
            out.append(nline(cmd))
        if not op["coolant_off"]:
            # Default coolant off if we detected coolant on
            if op["coolant_on"]:
                out.append(nline("M9"))

        out.append(nline("M5"))
        out.append(nline("G53 G0 Z0."))

        if is_last:
            out.append(nline("G53 G0 X0. Y0."))

    out.append(nline("M30"))
    out.append("")
    out.append("%")

    # Write output
    out_path = output
    if not os.path.isabs(out_path):
        out_path = os.path.join(script_dir, out_path)

    with open(out_path, "w", newline="\n") as f:
        f.write("\n".join(out) + "\n")

    print(f"Combined {len(files)} operations into: {out_path}")
    print(f"Program: {program}")
    for entry in files:
        print(f"  {entry['file']} -> {entry['tool']}")


def main():
    files, output, program, do_rapids = parse_args(sys.argv[1:])
    combine(files, output, program, do_rapids)


if __name__ == "__main__":
    main()

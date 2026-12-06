#!/usr/bin/env python3
"""Find proven reset-time X pessimism in a flat GF180 7-track gate netlist.

For more info see ../test/README.md & how ../test/Makefile calls this script.

Examples (Python 3.10+, standard library only):
  python3 gf180_reset_x.py design.pnl.v
  python3 gf180_reset_x.py design.pnl.v --patch design.sim.v --diff
  python3 gf180_reset_x.py design.pnl.v --reset reset --active 1

The only fixed signal is the asserted reset. All other primary inputs and
state bits are independent Boolean variables in the proof. The four-state
pass starts them all at X. This is a settled, single-edge analysis. It
does not model delays, timing checks, power faults or multi-cycle reset.
Use the generated netlist only for functional simulation.
"""

import argparse
from collections import Counter
from dataclasses import dataclass
import difflib
from functools import lru_cache
from pathlib import Path
import re
import sys


NET = r"(?:\\[^\s]+|[A-Za-z_$][\w$]*(?:\[\d+\])?|1'[bB][01])"
CELL = re.compile(
    r"\bgf180mcu_fd_sc_mcu7t5v0__(\w+)\s+(\\\S+|[\w$]+)\s*\((.*?)\)\s*;",
    re.S,
)
PIN = re.compile(r"\.(\w+)\(\s*(" + NET + r")\s*\)")
ASSIGN = re.compile(r"\bassign\s+(" + NET + r")\s+=\s*(" + NET + r")\s*;")
INPUT = re.compile(r"\binput\s+(?:wire\s+)?(?:\[(\d+)\s*:\s*(\d+)\]\s*)?(" + NET + r")\s*;")
FLOP = re.compile(r"dff(?:q|nq|rnq|snq|rsnq)")
X = None


@dataclass(frozen=True)
class Node:
    op: str
    args: tuple


@dataclass(frozen=True)
class Candidate:
    instance: str
    q: str
    d: str
    value: int
    variables: int
    span: tuple


def operation(name, pins):
    """Translate the supported cell families into simple Boolean gates."""
    if name in {"tieh", "tiel"}:
        return int(name == "tieh")
    if name in {"inv", "clkinv", "buf", "clkbuf"}:
        return Node("not" if name.endswith("inv") else "buf", (pins["I"],))
    if name in {"mux2", "mux4"}:
        low = Node("mux", (pins["S" if name == "mux2" else "S0"], pins["I0"], pins["I1"]))
        if name == "mux2":
            return low
        high = Node("mux", (pins["S0"], pins["I2"], pins["I3"]))
        return Node("mux", (pins["S1"], low, high))
    compound = re.fullmatch(r"(aoi|oai)([1-4]+)", name)
    if compound:
        inner, outer = ("and", "or") if compound[1] == "aoi" else ("or", "and")
        groups = []
        for letter, size in zip("ABCD", map(int, compound[2])):
            inputs = tuple(pins[letter + str(i)] for i in range(1, size + 1)) if size > 1 else (pins[letter],)
            groups.append(Node(inner, inputs))
        return Node("not", (Node(outer, tuple(groups)),))
    simple = re.fullmatch(r"(and|or|xor|nand|nor|xnor)([2-4])", name)
    if simple:
        kind, size = simple.groups()
        inputs = tuple(pins[f"A{i}"] for i in range(1, int(size) + 1))
        inverted = {"nand": "and", "nor": "or", "xnor": "xor"}
        gate = Node(inverted.get(kind, kind), inputs)
        return Node("not", (gate,)) if kind in inverted else gate
    return Node("unsupported", (name,))


class Netlist:
    def __init__(self, source):
        # Preserve offsets for the diff, including offsets after comments.
        clean = re.sub(r"/\*.*?\*/|//[^\n]*", lambda m: re.sub(r"[^\n]", " ", m[0]), source, flags=re.S)
        if len(re.findall(r"(?m)^\s*module\s+", clean)) != 1 or len(re.findall(r"(?m)^\s*endmodule\b", clean)) != 1:
            raise ValueError("expected one flat module")
        self.source = source
        self.drivers = {}
        self.inputs = set()
        self.flops = []
        self.unmodelled = Counter()
        self.insertion = None
        for high, low, name in INPUT.findall(clean):
            if high:
                self.inputs.update(f"{name}[{i}]" for i in range(min(int(high), int(low)), max(int(high), int(low)) + 1))
            else:
                self.inputs.add(name)
        for match in ASSIGN.finditer(clean):
            self.add_driver(match[1], match[2])
        for match in CELL.finditer(clean):
            if self.insertion is None:
                self.insertion = source.rfind("\n", 0, match.start()) + 1
            name = re.sub(r"_\d+$", "", match[1])
            pins_found = {pin[1]: pin for pin in PIN.finditer(match[3])}
            pins = {label: pin[2] for label, pin in pins_found.items()}
            if FLOP.fullmatch(name) and {"D", "Q"} <= pins.keys():
                self.add_driver(pins["Q"], Node("variable", (pins["Q"],)))
                span = tuple(match.start(3) + offset for offset in pins_found["D"].span(2))
                self.flops.append((match[2], pins["Q"], pins["D"], span))
                continue
            outputs = set(pins) & {"Z", "ZN", "Q", "QN"}
            if not outputs and name.startswith(("fill", "endcap", "tap", "antenna")):
                continue
            try:
                gate = operation(name, pins)
            except KeyError:
                gate = Node("unsupported", (name,))
            if isinstance(gate, Node) and gate.op == "unsupported":
                self.unmodelled[name] += 1
            for pin in outputs:
                self.add_driver(pins[pin], gate)
        if not self.flops:
            raise ValueError("no supported GF180 flip-flops found")

    def add_driver(self, net, expr):
        self.drivers[net] = Node("unsupported", ("multiple drivers",)) if net in self.drivers else expr

    def analyse(self, reset, active, limit):
        if reset not in self.inputs:
            raise ValueError(f"{reset!r} is not a declared primary input")
        if reset in self.drivers:
            raise ValueError(f"{reset!r} also has an internal driver")
        stack = set()

        @lru_cache(None)
        def resolve(net):
            if net == reset:
                return active
            if net.lower() in {"1'b0", "1'b1"}:
                return int(net[-1])
            if net in stack:
                return Node("unsupported", ("combinational cycle",))
            stack.add(net)
            try:
                if net in self.drivers:
                    return reduce(self.drivers[net])
                if net in self.inputs:
                    return Node("variable", (net,))
                return Node("unsupported", ("unresolved driver",))
            finally:
                stack.remove(net)

        def reduce(expr):
            if isinstance(expr, str):
                return resolve(expr)
            if isinstance(expr, int) or expr.op in {"unsupported", "variable"}:
                return expr
            args = tuple(reduce(arg) for arg in expr.args)
            if expr.op == "buf":
                return args[0]
            if expr.op == "mux":
                select, low, high = args
                if select in (0, 1):
                    return (low, high)[select]
                if low == high:
                    return low
            if expr.op in {"and", "or"}:
                controlling = int(expr.op == "or")
                if controlling in args:
                    return controlling
                args = tuple(arg for arg in args if arg != 1 - controlling)
                if len(args) <= 1:
                    return args[0] if args else 1 - controlling
            if all(isinstance(arg, int) for arg in args):
                return logic(expr.op, args, 1)
            return Node(expr.op, args)

        found = []
        counts = Counter()
        for instance, q, d, span in self.flops:
            try:
                expr = resolve(d)
                if isinstance(expr, int):
                    counts["known with X inputs"] += 1
                    continue
                variables, unsupported = leaves(expr, limit)
                if unsupported:
                    counts[unsupported] += 1
                    continue
                value = prove_constant(expr, variables)
            except RecursionError:
                counts["cone too deep"] += 1
                continue
            if value is not None:
                found.append(Candidate(instance, q, d, value, len(variables), span))
            else:
                counts["depends on unknown inputs or state"] += 1
        return found, counts

    def patched(self, candidates, reset, active):
        if not candidates:
            return self.source
        edits = []
        declarations = []
        for i, candidate in enumerate(candidates, 1):
            name = f"reset_x_sim_d_{i}"
            while re.search(rf"\b{name}\b", self.source):
                name += "_"
            original = candidate.d
            asserted = reset if active else f"!{reset}"
            declarations.append(f" wire {name};\n assign {name} = {asserted} ? 1'b{candidate.value} : {original} ;\n")
            start, end = candidate.span
            edits.append((start, end, name))
        edits.append((self.insertion, self.insertion,
                      " // Simulation only: expose proved reset values to four-state simulation.\n"
                      + "".join(declarations)))
        output = self.source
        for start, end, replacement in sorted(edits, reverse=True):
            output = output[:start] + replacement + output[end:]
        return output


def leaves(expr, limit):
    """Collect independent Boolean variables, stopping before large proofs."""
    pending = [expr]
    scanned = set()
    variables = set()
    while pending:
        node = pending.pop()
        if isinstance(node, int) or id(node) in scanned:
            continue
        scanned.add(id(node))
        if node.op == "unsupported":
            return (), f"unsupported cone ({node.args[0]})"
        if node.op == "variable":
            variables.add(node.args[0])
            if len(variables) > limit:
                return (), "over proof variable limit"
        else:
            pending.extend(node.args)
    return sorted(variables), None


def logic(op, args, mask):
    if op == "not":
        return mask ^ args[0]
    if op == "mux":
        select, low, high = args
        return ((mask ^ select) & low) | (select & high)
    result = mask if op == "and" else 0
    for arg in args:
        if op == "and":
            result &= arg
        elif op == "or":
            result |= arg
        elif op == "xor":
            result ^= arg
        else:
            raise ValueError(f"unknown operation {op}")
    return result


def prove_constant(expr, variables):
    """Evaluate all Boolean assignments in parallel, one assignment per bit."""
    width = 1 << len(variables)
    mask = (1 << width) - 1
    patterns = {}
    for i, name in enumerate(variables):
        block = 1 << i
        patterns[name] = mask // ((1 << block) + 1) << block

    memo = {}

    def evaluate(node):
        if isinstance(node, int):
            return mask if node else 0
        identity = id(node)
        if identity not in memo:
            memo[identity] = patterns[node.args[0]] if node.op == "variable" else logic(
                node.op, tuple(evaluate(arg) for arg in node.args), mask
            )
        return memo[identity]

    result = evaluate(expr)
    if result == 0:
        return 0
    if result == mask:
        return 1
    return X


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("netlist", type=Path)
    parser.add_argument("--reset", default="rst_n", help="scalar primary reset input (default: rst_n)")
    parser.add_argument("--active", type=int, choices=(0, 1), default=0, help="asserted reset value (default: 0)")
    parser.add_argument("--max-variables", type=int, choices=range(1, 19), default=12,
                        metavar="N", help="maximum independent variables in a proof (1–18, default: 12)")
    parser.add_argument("--patch", type=Path, help="write a new simulation-only netlist")
    parser.add_argument("--diff", action="store_true", help="print a unified patch to stdout")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z_$][\w$]*", args.reset):
        parser.error("--reset must be an unescaped scalar port name")
    try:
        netlist = Netlist(args.netlist.read_text())
        candidates, counts = netlist.analyse(args.reset, args.active, args.max_variables)
        print(f"{args.reset}={args.active}: {len(candidates)} proven candidates from {len(netlist.flops)} flop D inputs",
              file=sys.stderr)
        for c in candidates:
            print(f"  {c.instance}  Q={c.q}  D={c.d}  X -> {c.value} "
                  f"for all {1 << c.variables} assignments", file=sys.stderr)
        for reason, count in counts.most_common():
            print(f"  {count:5}  {reason}", file=sys.stderr)
        if netlist.unmodelled:
            print(f"  Unmodelled cell families: {dict(netlist.unmodelled)}", file=sys.stderr)
        if args.patch or args.diff:
            patched = netlist.patched(candidates, args.reset, args.active)
            if args.patch:
                with args.patch.open("x") as output:
                    output.write(patched)
                print(f"Wrote {args.patch}", file=sys.stderr)
            if args.diff:
                sys.stdout.writelines(difflib.unified_diff(
                    netlist.source.splitlines(keepends=True), patched.splitlines(keepends=True),
                    fromfile=str(args.netlist), tofile=str(args.patch or args.netlist),
                ))
    except (OSError, ValueError) as error:
        parser.exit(2, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()

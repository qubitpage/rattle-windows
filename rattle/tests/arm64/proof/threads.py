#!/usr/bin/env python3
# Copyright 2026 Qubitpage LIMITED
# SPDX-License-Identifier: Apache-2.0
"""Proves that threads can see nothing on ARM64 that x86-64 would not show them.

Rattle's theorem about the x86-64 code holds on a machine whose threads have store buffers (x86-TSO). ARM64 promises less, and
the translator makes up for it with barriers. This proves, for any number of threads, accesses and places, that each run of the
ARM64 code that the processor's rules allow has a run of the x86-64 code that x86-TSO allows, with the same reads and writes.
There is no bound: Z3 is given the rules and the denial of each lemma, and finds that they contradict each other.

The rules of ARM64 are those of its manual (B2.3; Deacon's aarch64.cat), of which only the ones used are assumed:

- internal     a thread sees its own accesses to one place in the program's order;
- atomic       no other thread writes between the two halves of an exclusive pair that succeeded;
- external     one order `lt` holds whatever one thread sees of another's accesses (rfe, coe, fre), and what barriers order:
               `dmb ish` all before it to all after it, `dmb ishld` loads before it to all after it, and a load-acquire
               (`ldaxr`) itself to all after it.

What the translator emits, which prove.py, `ops.rt` and `barriers.py` check in the code:

- a load that may race is followed by `dmb ishld`, and a store that may race follows `dmb ish`, with no access in between;
- a locked instruction is `dmb ish; ldaxr; stlxr, repeated until it succeeds; dmb ish`;
- any other access is `plain` and has no barrier.

One thing is assumed of the program: a plain access never races. It and any access of another thread to the same place, if one of
them writes, are ordered by the program's order and by synchronizing reads of other threads' synchronizing writes. This is what
Rattle's semantics demands of safe and proved code; the last part of `README.md` says how it carries over.

The runs of x86-TSO are described as in Alglave et al.'s x86tso.cat: internal, atomic, and an order (`ghb`) of what one thread
sees of another's, of the program's order but for a store before a load, and of all around a locked instruction.

Run it with Z3's Python package. `--control` leaves out one rule or barrier at a time, and each time some proof has to fail.
"""
import sys
from z3 import (And, BoolSort, Const, Consts, DeclareSort, Distinct, Exists, ForAll, Function, Implies, Not, Or, Solver, sat, unsat,
                Bool, is_true)

E, T, P = DeclareSort("Event"), DeclareSort("Thread"), DeclareSort("Place")
a, b, c, d, r, w, x, y = Consts("a b c d r w x y", E)


def predicate(name, *sorts):
    return Function(name, *sorts, BoolSort())


# What there is. A fence is an event of its own. The first write to each place belongs to no thread.
reads, writes, full, light = (predicate(n, E) for n in ("reads", "writes", "full", "light"))
plain, first = predicate("plain", E), predicate("first", E)
thread, place = Function("thread", E, T), Function("place", E, P)
po = predicate("po", E, E)  # the program's order
source = Function("source", E, E)  # the write that a read returns
co = predicate("co", E, E)  # the order of the writes to a place
lt = predicate("lt", E, E)  # ARM64's external order, made total
locked = predicate("locked", E)
other = Function("other", E, E)  # the other half of a locked pair
is_locked = predicate("is_locked", E)  # of a locked instruction: one of a pair, or the load of a `cmpxchg` that fails
after, before = Function("after", E, E), Function("before", E, E)  # the barriers of an access
last = Function("last", E, E)  # the one after a `cmpxchg` that fails


def access(e):
    return Or(reads(e), writes(e))


def sync(e):
    return And(access(e), Not(plain(e)), Not(first(e)))


def external(e, f):
    return Or(first(e), first(f), thread(e) != thread(f))


def reads_from(e, f):
    return And(reads(f), source(f) == e)


def overtakes(e, f):
    """`fr`: the read `e` returns a write that `f` comes after."""
    return And(reads(e), writes(f), co(source(e), f))


SHAPE = {
    "kinds": ForAll([a], And(Not(And(reads(a), writes(a))), Implies(Or(full(a), light(a)), Not(access(a))),
                             Not(And(full(a), light(a))), Implies(first(a), And(writes(a), plain(a))))),
    "po is an order": ForAll([a, b, c], And(Not(po(a, a)), Implies(And(po(a, b), po(b, c)), po(a, c)))),
    "po is a thread's": ForAll([a, b], And(Implies(po(a, b), And(thread(a) == thread(b), Not(first(a)), Not(first(b)))),
                                           Implies(And(thread(a) == thread(b), a != b, Not(first(a)), Not(first(b))),
                                                   Or(po(a, b), po(b, a))))),
    "sources": ForAll([a], Implies(reads(a), And(writes(source(a)), place(source(a)) == place(a)))),
    "co is an order": ForAll([a, b, c], And(Not(co(a, a)), Implies(And(co(a, b), co(b, c)), co(a, c)))),
    "co is a place's": ForAll([a, b], And(Implies(co(a, b), And(writes(a), writes(b), place(a) == place(b), Not(first(b)))),
                                          Implies(And(writes(a), writes(b), place(a) == place(b), a != b), Or(co(a, b), co(b, a))))),
    "pairs": ForAll([a], Implies(locked(a), And(sync(a), locked(other(a)), other(other(a)) == a, reads(a) == writes(other(a)),
                                                place(a) == place(other(a)), thread(a) == thread(other(a))))),
    "a pair's read is first": ForAll([a], Implies(And(locked(a), reads(a)), po(a, other(a)))),
    "locked": ForAll([a], And(Implies(locked(a), is_locked(a)), Implies(is_locked(a), And(sync(a), Implies(writes(a), locked(a)))))),
    "nothing within a pair": ForAll([a, b], Implies(And(locked(a), reads(a), access(b)), Not(And(po(a, b), po(b, other(a)))))),
}

INTERNAL = {
    "internal": ForAll([a, b], Implies(And(po(a, b), place(a) == place(b)), And(
        Implies(And(writes(a), writes(b)), co(a, b)),
        Implies(And(writes(a), reads(b)), Or(source(b) == a, co(a, source(b)))),
        Implies(And(reads(a), writes(b)), And(source(a) != b, co(source(a), b))),
        Implies(And(reads(a), reads(b)), Or(source(a) == source(b), co(source(a), source(b))))))),
}

ATOMIC = {
    "atomic": ForAll([a, b], Implies(And(locked(a), reads(a), writes(b)), Not(And(co(source(a), b), co(b, other(a)))))),
}

EXTERNAL = {
    "lt is an order": ForAll([a, b, c], And(Not(lt(a, a)), Implies(And(lt(a, b), lt(b, c)), lt(a, c)),
                                            Implies(a != b, Or(lt(a, b), lt(b, a))))),
    "first is first": ForAll([a, b], Implies(And(first(a), Not(first(b))), lt(a, b))),
    "rfe": ForAll([a, b], Implies(And(reads_from(a, b), external(a, b)), lt(a, b))),
    "coe": ForAll([a, b], Implies(And(co(a, b), external(a, b)), lt(a, b))),
    "fre": ForAll([a, b], Implies(And(overtakes(a, b), external(a, b)), lt(a, b))),
    "dmb ish": ForAll([a, b, c], Implies(And(po(a, b), po(b, c), access(a), full(b), access(c)), lt(a, c))),
    "dmb ishld": ForAll([a, b, c], Implies(And(po(a, b), po(b, c), reads(a), light(b), access(c)), lt(a, c))),
    "acquire": ForAll([a, b], Implies(And(po(a, b), locked(a), reads(a), access(b)), lt(a, b))),
}


def next_to(e, f):
    """No access lies between them, whichever comes first."""
    return ForAll([d], Implies(access(d), Not(Or(And(po(e, d), po(d, f)), And(po(f, d), po(d, e))))))


EMITTED = {
    "after a load": ForAll([a], Implies(And(sync(a), reads(a), Not(locked(a))),
                                        And(light(after(a)), po(a, after(a)), next_to(a, after(a))))),
    "before a store": ForAll([a], Implies(And(sync(a), writes(a), Not(locked(a))),
                                          And(full(before(a)), po(before(a), a), next_to(a, before(a))))),
    "before a locked one": ForAll([a], Implies(And(locked(a), reads(a)),
                                               And(full(before(a)), po(before(a), a), next_to(a, before(a))))),
    "after a locked one": ForAll([a], Implies(And(locked(a), writes(a)),
                                              And(full(after(a)), po(a, after(a)), next_to(a, after(a))))),
    "around a failed one": ForAll([a], Implies(And(is_locked(a), Not(locked(a))),
                                               And(full(before(a)), po(before(a), a), next_to(a, before(a)),
                                                   full(last(a)), po(a, last(a)), next_to(a, last(a))))),
}

ARM = {**SHAPE, **INTERNAL, **ATOMIC, **EXTERNAL, **EMITTED}


def up_to(e, f):
    return Or(e == f, po(e, f))


def handed(e, f, s, t):
    """`e` comes before `f` by the read `t` of another thread's write `s`."""
    return And(sync(s), sync(t), writes(s), reads_from(s, t), external(s, t), access(e), access(f), up_to(e, s), up_to(t, f))


def follows(e, f):
    """x86-TSO's order within a thread, which `ghb` has: `ppo` and what a locked instruction orders."""
    return And(po(e, f), access(e), access(f), Or(Not(And(writes(e), reads(f))), is_locked(e), is_locked(f)))


# x86 orders all of an external edge of `ghb`. With one plain end, the program orders it, one way or the other.
def edge(e, f):
    return And(external(e, f), Or(reads_from(e, f), co(e, f), overtakes(e, f)))


s, t = Consts("s t", E)
later = predicate("later", E, E)  # what is `handed`, step after step

LEMMAS = [
    # `ghb` has no cycle. A cycle has an edge from one thread to another, as the program's order has none. Each such edge is
    # one between synchronizing accesses (1), or a plain one, which the program orders (2, 3). So a cycle is made of steps
    # between synchronizing accesses, each in `lt` (1, 4, 5), which has no cycle.
    ("1 what one thread sees of another's synchronizing accesses is in lt", [],
     Implies(And(edge(a, b), sync(a), sync(b)), lt(a, b))),
    ("2 a hand-over is in lt", [], Implies(handed(a, b, s, t), lt(a, b))),
    ("3 a plain edge goes the way of the hand-overs", [],
     Implies(And(edge(a, b), lt(b, a)), False)),
    ("4 a synchronizing access comes before a later one, but for a store before a load", [],
     Implies(And(sync(a), sync(b), po(a, b), Not(And(writes(a), reads(b)))), lt(a, b))),
    ("4a a synchronizing load comes before all later accesses", [], Implies(And(sync(a), reads(a), po(a, b), access(b)), lt(a, b))),
    ("4b all earlier accesses come before a synchronizing store", [], Implies(And(sync(b), writes(b), po(a, b), access(a)), lt(a, b))),
    ("5 a path in one thread from a store to a load has a locked access, and then its ends are in lt", [],
     Implies(And(up_to(a, c), follows(c, d), up_to(d, b), writes(c), reads(d), access(a), access(b)), lt(a, b))),
    ("5a an edge from a store to a load in one thread has a locked end", [],
     Implies(And(follows(a, b), writes(a), reads(b)), Or(is_locked(a), is_locked(b)))),
    ("5b a locked access comes after all earlier ones and before all later ones", [],
     Implies(And(po(a, b), access(a), access(b), Or(is_locked(a), is_locked(b))), Or(lt(a, b), locked(a)))),
    ("5c but a pair's store, which comes before all later ones", [],
     Implies(And(po(a, b), access(b), locked(a)), lt(a, b))),
    ("6 within a thread, co and fr follow the program's order", [],
     Implies(And(Not(external(a, b)), a != b, Or(co(a, b), overtakes(a, b))), po(a, b))),
    # The two halves of a locked pair can be made neighbours in the order: what follows the first follows the second.
    ("7 what comes after a pair's load comes after its store: another's write", [],
     Implies(And(locked(a), reads(a), overtakes(a, b), b != other(a), external(a, b)), And(co(other(a), b), lt(other(a), b)))),
    ("7a and the thread's own accesses", [],
     Implies(And(locked(a), reads(a), po(a, b), access(b), b != other(a)), And(po(other(a), b), lt(other(a), b)))),
    ("7b and nothing else follows it: no read returns what a load leaves", [], Implies(And(locked(a), reads(a)), Not(reads_from(a, b)))),
]

# A `cmpxchg` that fails writes the old value back on x86, and nothing on ARM64. Given a run that x86-TSO allows but for one such
# load `r`, with its order `lt` in which each pair's halves are neighbours, this puts the write `x` right after `r`, and lets the
# reads of the same write that come later read from it. The result is again such a run. So all of them can be put in, in turn.
r0, x0 = Consts("r0 x0", E)


def is_older(e):
    return Or(e == r0, lt(e, r0))


def lt2(e, f):
    return Or(And(e != x0, f != x0, lt(e, f)), And(f == x0, e != x0, is_older(e)), And(e == x0, f != x0, Not(is_older(f))))


def po2(e, f):
    return Or(And(e != x0, f != x0, po(e, f)), And(f == x0, e != x0, up_to(e, r0)), And(e == x0, f != x0, po(r0, f)))


def is_moved(e):
    return And(reads(e), e != r0, source(e) == source(r0), lt(r0, e))


def from2(e, f):
    return Or(And(e == x0, is_moved(f)), And(e != x0, reads(f), f != x0, source(f) == e, Not(is_moved(f))))


def co2(e, f):
    return Or(And(e != x0, f != x0, co(e, f)), And(f == x0, e != x0, Or(e == source(r0), co(e, source(r0)))),
              And(e == x0, f != x0, co(source(r0), f)))


def fr2(e, f):
    return Exists([c], And(from2(c, e), co2(c, f)))


def writes2(e):
    return Or(e == x0, writes(e))


def reads2(e):
    return And(e != x0, reads(e))


def external2(e, f):
    return Or(And(e != x0, f != x0, external(e, f)), And(e == x0, f != x0, external(r0, f)), And(f == x0, e != x0, external(e, r0)))


def place2(e, f):
    return Or(And(e != x0, f != x0, place(e) == place(f)), And(e == x0, place(r0) == place(f)), And(f == x0, place(r0) == place(e)))


single = And(reads(r0), sync(r0), Not(locked(r0)))  # a locked instruction's load that has no store yet

TSO = {
    **SHAPE, **INTERNAL, **ATOMIC,
    "lt is an order": EXTERNAL["lt is an order"], "first is first": EXTERNAL["first is first"],
    "single": And(single, is_locked(r0)),
    "new": And(Not(access(x0)), Not(full(x0)), Not(light(x0)), Not(first(x0)), Not(is_locked(x0)),
               ForAll([a], And(Not(po(x0, a)), Not(po(a, x0)), source(a) != x0))),
    "program": ForAll([a, b], Implies(And(po(a, b), access(a), access(b), Or(Not(And(writes(a), reads(b))), is_locked(a), is_locked(b))),
                                      lt(a, b))),
    "seen": ForAll([a, b], Implies(And(external(a, b), reads_from(a, b)), lt(a, b))),
    "co": ForAll([a, b], Implies(co(a, b), lt(a, b))),
    "fr": ForAll([a, b], Implies(overtakes(a, b), lt(a, b))),
    "neighbours": ForAll([a, b], Implies(And(locked(a), reads(a), access(b)), Not(And(lt(a, b), lt(b, other(a)))))),
}


def access2(e):
    return Or(e == x0, access(e))


def locked2(e):
    return Or(e == x0, is_locked(e))


INSERTED = [
    ("8 the order is still one", Implies(And(access2(a), access2(b), access2(c)), And(
        Not(lt2(a, a)), Implies(And(lt2(a, b), lt2(b, c)), lt2(a, c)), Implies(a != b, Or(lt2(a, b), lt2(b, a)))))),
    ("8a it has the program's", Implies(And(po2(a, b), access2(a), access2(b), Or(Not(And(writes2(a), reads2(b))), locked2(a), locked2(b))),
                                        lt2(a, b))),
    ("8b and what threads see", Implies(And(external2(a, b), from2(a, b)), lt2(a, b))),
    ("8c and co", Implies(co2(a, b), lt2(a, b))),
    ("8d and fr", Implies(And(from2(c, a), co2(c, b)), lt2(a, b))),
    ("8e co is still an order of a place's writes", And(
        Not(co2(a, a)), Implies(And(co2(a, b), co2(b, c)), co2(a, c)),
        Implies(And(writes2(a), writes2(b), place2(a, b), a != b), Or(co2(a, b), co2(b, a))))),
    ("8f a read has one source, a write to its place", Implies(reads2(a), And(
        Exists([c], from2(c, a)), Implies(And(from2(b, a), from2(c, a)), b == c), Implies(from2(b, a), And(writes2(b), place2(b, a)))))),
    ("8g a thread sees its own accesses in order", Implies(And(po2(a, b), place2(a, b)), And(
        Implies(And(writes2(a), writes2(b)), co2(a, b)),
        Implies(And(writes2(a), reads2(b), from2(c, b)), Or(c == a, co2(a, c))),
        Implies(And(reads2(a), writes2(b), from2(c, a)), And(c != b, co2(c, b))),
        Implies(And(reads2(a), reads2(b), from2(c, a), from2(d, b)), Or(c == d, co2(c, d)))))),
    ("8h pairs are still atomic", And(
        Implies(And(locked(a), reads(a), from2(c, a), writes2(b)), Not(And(co2(c, b), co2(b, other(a))))),
        Implies(And(from2(c, r0), writes2(b)), Not(And(co2(c, b), co2(b, x0)))))),
    ("8i and neighbours", And(
        Implies(And(locked(a), reads(a), access2(b)), Not(And(lt2(a, b), lt2(b, other(a))))),
        Implies(access2(b), Not(And(lt2(r0, b), lt2(b, x0)))))),
]


def race_free(e, f):
    """If one of the two is plain, the program orders them, by hand-overs, each of which is in `lt` (2)."""
    return Implies(And(edge(e, f), Not(And(sync(e), sync(f)))), Or(first(e), later(e, f), later(f, e)))


LATER = ForAll([a, b], Implies(later(a, b), lt(a, b)))  # by 2, as `lt` is transitive


def check(rules, goal, seconds=60):
    it = Solver()
    it.set("timeout", seconds * 1000)
    it.add(*rules, Not(goal))
    return it.check()


def prove(arm, tso, quiet=False):
    """How many lemmas fail."""
    failed = []
    for name, extra, goal in LEMMAS:
        rules = list(arm.values()) + extra
        if name.startswith("3"):
            rules += [LATER, race_free(a, b)]
        found = check(rules, goal, 60 if not quiet else 20)
        if not quiet:
            print("PROVED" if found == unsat else f"NOT PROVED ({found})", name)
        if found != unsat:
            failed.append((name, found))
            if quiet:
                return failed
    for name, goal in INSERTED:
        found = check(tso.values(), goal, 60 if not quiet else 20)
        if not quiet:
            print("PROVED" if found == unsat else f"NOT PROVED ({found})", name)
        if found != unsat:
            failed.append((name, found))
            if quiet:
                return failed
    return failed


def can_fail():
    """The same of the second set of rules."""
    k = [Const(f"g{i}", E) for i in range(5)]
    it = Solver()
    it.set("timeout", 120000)
    it.add(Distinct(*k), ForAll([a], Or(*[a == e for e in k])), *TSO.values())
    i1, w1, one, again, new = k
    it.add(first(i1), sync(w1), writes(w1), Not(is_locked(w1)), one == r0, new == x0, source(r0) == w1, thread(w1) != thread(r0),
           reads(again), thread(again) == thread(w1), po(w1, again), source(again) == w1)
    return it.check()


def consistent():
    """Whether the rules allow a run at all, one with a message: otherwise all of this would be true of nothing."""
    k = [Const(f"e{i}", E) for i in range(12)]
    dw, f1, fw, rr, f2, dr, i1, i2, lr, lw, f3, f4 = k
    it = Solver()
    it.set("timeout", 120000)
    it.add(Distinct(*k), ForAll([a], Or(*[a == e for e in k])), *ARM.values())
    p, q = place(dw), place(fw)
    it.add(p != q, first(i1), first(i2), place(i1) == p, place(i2) == q, plain(dw), writes(dw), po(dw, fw), sync(fw), writes(fw),
           Not(locked(fw)), sync(rr), reads(rr), Not(locked(rr)), source(rr) == fw, place(rr) == q, thread(rr) != thread(fw), po(rr, dr),
           plain(dr), reads(dr), place(dr) == p, source(dr) == dw, locked(lr), reads(lr), other(lr) == lw)
    return it.check()


if __name__ == "__main__":
    if sys.argv[1:] == ["--control"]:
        missed = 0
        for part in ("internal", "atomic", "rfe", "coe", "fre", "dmb ish", "dmb ishld", *EMITTED, "neighbours"):
            arm, tso = ({k: v for k, v in rules.items() if k != part} for rules in (ARM, TSO))
            failed = prove(arm, tso, True)
            missed += not failed
            print(f"without {part}: " + (f"lemma {failed[0][0]} fails" if failed else "STILL PROVED"))
        sys.exit(missed != 0)
    found = consistent()
    fails = can_fail()
    print("the rules for the last part allow a `cmpxchg` that fails:", fails)
    print("the rules allow a run with a message and a locked pair:", found)
    sys.exit(len(prove(ARM, TSO)) != 0 or found != sat or fails != sat)

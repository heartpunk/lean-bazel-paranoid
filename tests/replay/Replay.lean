module
prelude
public import Replay.Left
public import Replay.Right

public abbrev Replay.total := Replay.left + Replay.right

public theorem Replay.answer : Replay.total = 61 := rfl

-- A nonempty footprint lets the comparison catch a dropped axiom report.
public theorem Replay.sameProp (p q : Prop) (h : p ↔ q) : p = q := propext h

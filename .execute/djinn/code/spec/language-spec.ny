# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.

# =============================================================================
# Ny language specification — every feature of the Ny language, exercised.
# =============================================================================
#
# This file is a complete survey of Ny: every declaration form, every type,
# every control-flow construct, every capability the language offers, written as
# one program.  It is a specification and a test fixture for the language
# profiles, the formatter, the refactoring tools and the CI standards — it is
# meant to be read, modified and extended, and it does not have to compile as a
# whole (some constructs illustrate features that need a runtime or a context
# this file does not provide).
#
# It is organised by feature area, each marked so a reader (or a tool) can find
# =============================================================================

module spec.language

import nil.std.core
import nil.std.collections
import nil.std.text

# =============================================================================
# 1. Modules and imports
# =============================================================================
# A module is a named unit (above).  Imports bring other modules' public names
# into scope; `import x.y` and qualified `x.y::name` both work.

# =============================================================================
# 2. Annotations
# =============================================================================
# Annotations attach metadata to declarations; they do not execute.  Stacked.

@doc(summary="A documented function", returns="its input plus one")
@spec(feature="annotations")
fn annotated(value: i64) -> i64
    return value + 1
end fn

# =============================================================================
# 3. Constants and type aliases
# =============================================================================

const MAX_BATCH: i64 = 100
const LIMIT: i32 = 42

type Identifier = text
type Count = i64

# =============================================================================
# 4. Scalar types and literals
# =============================================================================
# i8 i16 i32 i64, u8 u16 u32 u64, f32 f64, bool, text, char, byte.
# Literals: integers, floats (a `.` makes f64), text ("..."), char ('x'),
# booleans (true/false), formatted text ($"...").

fn scalars() -> i64
    let a: i64 = 9_223_372_036_854_775_807      # integer, underscores allowed
    let b: i32 = 42
    let c: u8 = 255
    let d: f64 = 3.14159
    let e: f32 = 2.5
    let g: bool = true
    let h: text = "hello"
    let i: char = 'x'
    let j: Identifier = "aliased type"           # type alias
    let k: text = $"formatted {b} and {c}"   # formatted text is an expression
    return a + b as i64 + c as i64
end fn

# =============================================================================
# 5. Compound types: array, vec, tuple, map, set
# =============================================================================

fn compounds() -> i64
    let arr: array<i64> = [1, 2, 3, 4, 5]
    let v: vec<i64> = vec_new<i64>()
    let t: (i64, text, bool) = (1, "one", true)   # tuple
    let m: map<text, i64> = map_new<text, i64>()
    let s: set<i64> = set_new<i64>()
    let r = 0..10                                  # range
    return arr[0] + t.0 as i64
end fn

# =============================================================================
# 6. Operators
# =============================================================================
# + - * / = == != < > <= >= :: . .. -> @
# Arithmetic, comparison, logical (&& || !), bitwise (& | ^ ~ << >>), assignment.

fn operators(x: i64, y: i64) -> bool
    let sum = x + y
    let diff = x - y
    let prod = x * y
    let quotient = x / y
    let rem = x % y
    let eq = x == y
    let ne = x != y
    let lt = x < y
    let le = x <= y
    let logical = (x > 0) && (y > 0) || !(x < 0)
    let bitwise = (x & y) | (x ^ y) ~ (x << 1)
    return eq && ne || lt && le || logical || (bitwise == 0)
end fn

# =============================================================================
# 7. Control flow: if / elseif / else, while, for, loop, match, switch
# =============================================================================

fn control_flow(n: i64) -> i64
    # if / elseif / else
    let result: i64 = 0
    if n > 0 then
        result = 1
    elseif n < 0 then
        result = -1
    else
        result = 0
    end if

    # while
    let mut counter: i64 = 0
    while counter < n
        counter = counter + 1
    end while

    # for ... in (range and collection)
    for i in 0..10
        counter = counter + i
    end for

    # loop with break / continue
    let mut guard: i64 = 0
    loop
        guard = guard + 1
        if guard > 5 then
            break
        end if
        if guard % 2 == 0 then
            continue
        end if
    end loop

    # match (pattern matching on enums, literals, bindings)
    let value: Result<i64, text> = Result.Ok(42)
    match value
        Result.Ok(inner) -> result = result + inner
        Result.Error(msg) -> result = result + 0
    end match

    # switch (equality cases, fallthrough, break, default)
    switch n
        case 1:
            result = result + 1
        case 2:
            result = result + 2
            break
        default:
            result = result + 0
    end switch

    return result
end fn

# =============================================================================
# 8. Enums (algebraic data types) with generics
# =============================================================================

pub enum Shape<T>
    Circle(T)
    Rectangle(T, T)
    Point

pub enum Outcome
    Success
    Failure(text)

fn enum_use() -> i64
    let shape: Shape<i64> = Shape.Circle(5)
    let outcome: Outcome = Outcome.Failure("bad")
    return 0
end fn

# =============================================================================
# 9. Structs
# =============================================================================

pub struct Point
    x: i64
    y: i64
end struct

pub struct Labelled
    name: text
    value: i64
end struct

fn structs() -> i64
    let p = Point { x: 3, y: 4 }
    let q = Labelled { name: "origin", value: 0 }
    p.x = 10                       # field assignment
    return p.x + q.value
end fn

# =============================================================================
# 10. Traits (interfaces) with generics and bounds
# =============================================================================

pub trait Described
    fn describe(self) -> text
end trait

pub trait Numeric<T>
    fn zero() -> T
    fn is_zero(self) -> bool
end trait

impl Described for Point
    fn describe(self) -> text
        return "point"
    end fn
end impl

# =============================================================================
# 11. Classes: inheritance, abstract, override, virtual dispatch
# =============================================================================

pub abstract class Reader
    pub abstract fn read(self) -> i32
    pub fn relay(self) -> i32
        return self.read() + 1
    end fn
end class

pub class ConstantReader inherits Reader
    value: i32
    pub override fn read(self) -> i32
        return self.value
    end fn
end class

pub class Counter inherits ConstantReader
    pub override fn read(self) -> i32
        return self.value * 2
    end fn
end class

fn classes() -> i32
    let concrete = ConstantReader { value: 41 }
    let reader: Reader = concrete          # ancestor view
    let doubled = Counter { value: 21 }
    let as_reader: Reader = doubled        # virtual dispatch selects Counter.read
    return reader.relay() + as_reader.read()
end fn

# =============================================================================
# 12. Generics (functions, impls, with bounds)
# =============================================================================

pub fn identity<T>(value: T) -> T
    return value
end fn

pub fn pair<T, U>(first: T, second: U) -> (T, U)
    return (first, second)
end fn

pub fn apply_twice<T>(value: T, f: fn(T) -> T) -> T
    return f(f(value))
end fn

# =============================================================================
# 13. Function-as-value (closures / higher-order)
# =============================================================================

fn double-it(x: i64) -> i64
    return x * 2
end fn

fn add-one(x: i64) -> i64
    return x + 1
end fn

fn higher_order() -> i64
    # A function passed as a value (fn type), and a named function called.
    let numbers: array<i64> = [1, 2, 3]
    let mapped = vec_map(numbers, add-one)
    return double-it(21)
end fn

# =============================================================================
# 14. Faults: raise / attempt / fault / recover (typed exceptions)
# =============================================================================

pub struct ReadFault
    message: text
end struct

fn may_fail() -> i32
    raise ReadFault { message: "input is unavailable" }
    return 0
end fn

fn faults() -> i32
    let mut recovered: i32 = 0
    attempt
        recovered = may_fail()
    fault ReadFault as problem when problem.message != ""
        recovered = -1
    recover
        # cleanup runs whether or not a fault was raised
    end attempt
    return recovered
end fn

# =============================================================================
# 15. Properties (compile-time contracts on return values)
# =============================================================================

fn proved_increment(x: i64) -> i64
    assert property(answer, answer == x + 1 when x < 9223372036854775807)
    return x + 1
end fn

# =============================================================================
# 16. Error handling: Result and Option
# =============================================================================

fn results_and_options() -> i64
    let ok: Result<i64, text> = Result.Ok(1)
    let err: Result<i64, text> = Result.Error("no")
    let some: Option<i64> = Option.Some(5)
    let none: Option<i64> = Option.None

    let mut total: i64 = 0
    if ok.is_ok() then
        total = total + ok.unwrap()
    end if
    match some
        Option.Some(v) -> total = total + v
        Option.None -> total = total + 0
    end match
    return total
end fn

# =============================================================================
# 17. Casting and conversion
# =============================================================================

fn casts() -> i64
    let wide: i64 = 42 as i64
    let narrow: i32 = wide as i32
    let floating: f64 = wide as f64
    let back: i64 = floating as i64
    return narrow as i64 + back
end fn

# =============================================================================
# 18. Visibility (pub / private) and the entry point
# =============================================================================

pub fn public_helper() -> i64
    return 1
end fn

fn private_helper() -> i64      # module-private
    return 2
end fn

fn main() -> i32
    let _ = annotated(1)
    let _ = scalars()
    let _ = compounds()
    let _ = operators(1, 2)
    let _ = control_flow(5)
    let _ = enum_use()
    let _ = structs()
    let _ = classes()
    let _ = identity(42)
    let _ = higher_order()
    let _ = faults()
    let _ = proved_increment(1)
    let _ = results_and_options()
    let _ = casts()
    let _ = public_helper() + private_helper()
    return 0
end fn

# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
module home.page

import nil.std.core
import nil.std.collections
import nil.std.text
import lambda.surface.scene
import nildisplay

# Each page owns just the current Lambda scene and its label handles.
struct Page
    canvas: Scene
    words: vec<text>
end struct

pub struct Home
    rows: vec<text>
    mode: text
    input: text
    busy: bool
    dark: bool
end struct

pub fn field(row: vec<text>, index: i32) -> text
    return vec_get(row, index).unwrap_or("")
end fn

pub fn record_at(ui: Home, i: i32) -> vec<text>
    return split(field(ui.rows, i), "\t")
end fn

pub fn showing_checks(ui: Home) -> bool
    return field(record_at(ui, 0), 6) == "checks"
end fn

fn brief(s: text, limit: i32) -> text
    if s.len() <= limit then return s end if
    # Keep the right end of a path in view. Never split a UTF-8 continuation.
    let mut start = s.len() - limit + 2
    let bytes = to_bytes(s)
    while start < bytes.len() and bytes[start] >= 128 and bytes[start] < 192
        start = start + 1
    end while
    return "…" + s.substr(start, s.len() - start)
end fn

fn label(p: Page, x: i32, y: i32, value: text, size: i32, role: i32)
    let slot = vec_length(p.words)
    let stored = vec_push(p.words, value)
    p.canvas = text_at(p.canvas, depth_surface, role, x, y, slot, value.len(), size)
end fn

fn rule(p: Page, left: i32, right: i32, y: i32)
    p.canvas = line(p.canvas, depth_surface, role_line, left, y, right, y, false)
end fn

fn button(p: Page, x: i32, y: i32, w: i32, title: text, enabled: bool)
    let mut ink = role_ink_dim
    if enabled then
        ink = role_ink
        p.canvas = corner_marks(p.canvas, depth_surface, role_ink, x, y, w, 46, 7)
    end if
    label(p, x + 10, y + 10, title, text_label, ink)
end fn

fn metric(p: Page, x: i32, title: text, count: text, warn: bool)
    let mut ink = role_display
    if warn and count != "0" then ink = role_accent end if
    label(p, x, 137, title, text_ambient, role_ink)
    label(p, x, 161, count, text_reading, ink)
end fn

fn panel_tab(p: Page, x: i32, title: text, active: bool)
    let mut ink = role_ink
    if active then
        ink = role_accent
        p.canvas = line(p.canvas, depth_surface, ink, x, 89, x + 48, 89, false)
    end if
    label(p, x, 55, title, text_label, ink)
end fn

fn header(p: Page, ui: Home, info: vec<text>)
    p.canvas = ring(p.canvas, depth_surface, role_ink, 48, 67, 24, true)
    p.canvas = ring(p.canvas, depth_surface, role_accent, 48, 67, 12, false)
    p.canvas = line(p.canvas, depth_surface, role_accent, 43, 74, 53, 60, false)
    label(p, 80, 40, "Djinn Home", text_reading, role_display)
    panel_tab(p, 257, "Projects", not showing_checks(ui))
    panel_tab(p, 357, "Checks", showing_checks(ui))
    label(p, 448, 58, "TAB", text_ambient, role_ink_dim)
    label(p, 594, 55, "LOCAL     " + field(info, 0), text_label, role_ink)
    button(p, 766, 42, 92, "Refresh   R", true)
    let mut theme = "Dark   T"
    if ui.dark then theme = "Light   T" end if
    button(p, 878, 42, 88, theme, true)
    rule(p, 34, 966, 112)
    let n = record_at(ui, 1)
    metric(p, 36, "PROJECTS", field(n, 0), false)
    if showing_checks(ui) then
        metric(p, 146, "BUILD PASS", field(n, 1), false)
        metric(p, 262, "CI PASS", field(n, 2), false)
        metric(p, 360, "FAILED PROJECTS", field(n, 3), true)
        metric(p, 493, "INDEX PASS", field(n, 4), false)
        metric(p, 615, "FINDINGS", field(n, 5), true)
        metric(p, 725, "VERSION ISSUES", field(n, 6), true)
        metric(p, 866, "TAG AT HEAD", field(n, 7), false)
    else
        metric(p, 146, "CLEAN", field(n, 1), false)
        metric(p, 252, "CHANGED", field(n, 2), false)
        metric(p, 360, "NEED ATTENTION", field(n, 3), true)
        metric(p, 496, "BEHIND ORIGIN", field(n, 7), false)
        metric(p, 632, "STAGED", field(n, 4), false)
        metric(p, 733, "UNSTAGED", field(n, 5), false)
        metric(p, 854, "CONFLICT PATHS", field(n, 6), true)
    end if
    rule(p, 34, 966, 238)
end fn

fn tab(p: Page, x: i32, title: text, active: bool)
    let mut colour = role_ink
    if active then
        colour = role_accent
        p.canvas = line(p.canvas, depth_surface, colour, x, 304, x + 34, 304, false)
    end if
    label(p, x, 271, title, text_label, colour)
end fn

fn result_ink(status: text) -> i32
    if status == "passed" then return role_ink end if
    if status == "failed" or status == "incomplete" then return role_accent end if
    return role_ink_dim
end fn

fn outcome(p: Page, x: i32, y: i32, status: text)
    let mut short = status
    if status == "none" then short = "—"
    else if status == "passed" then short = "pass"
    else if status == "failed" then short = "fail"
    else if status == "incomplete" then short = "error"
    else if status == "working" then short = "edits"
    else if status == "unverified" then short = "prior" end if
    label(p, x, y, short, text_label, result_ink(status))
end fn

fn projects(p: Page, ui: Home, info: vec<text>)
    let filter = field(info, 1)
    tab(p, 36, "All", filter == "all")
    let checks = showing_checks(ui)
    if checks then tab(p, 90, "Failed", filter == "failed")
    else tab(p, 90, "Changed", filter == "changed") end if
    tab(p, 177, "Attention", filter == "attention")
    button(p, 317, 261, 185, "/   " + brief(field(info, 2), 20), true)
    label(p, 49, 338, "PROJECT", text_ambient, role_ink_dim)
    if checks then
        label(p, 217, 338, "VERSION", text_ambient, role_ink_dim)
        label(p, 322, 338, "BUILD", text_ambient, role_ink_dim)
        label(p, 384, 338, "CI", text_ambient, role_ink_dim)
        label(p, 444, 338, "INDEX", text_ambient, role_ink_dim)
    else
        label(p, 246, 338, "BRANCH", text_ambient, role_ink_dim)
        label(p, 409, 338, "STATE", text_ambient, role_ink_dim)
    end if
    let mut i: i32 = 0
    while i < 8
        let row = record_at(ui, 3 + i)
        let y = 374 + 61 * i
        if field(row, 0) != "-" then
            let mut ink = role_ink
            if field(row, 0) == "1" then
                p.canvas = corner_marks(p.canvas, depth_surface, role_accent, 34, y, 468, 52, 10)
                ink = role_accent
            end if
            if checks then
                if field(row, 6) == "1" then
                    label(p, 37, y + 12, "!", text_label, role_accent)
                end if
                let version = field(row, 2)
                let mut tint = role_ink
                if version == "invalid" or version == "mismatch" then tint = role_accent end if
                label(p, 49, y + 12, brief(field(row, 1), 20), text_label, ink)
                label(p, 217, y + 12, brief(version, 12), text_label, tint)
                outcome(p, 322, y + 12, field(row, 3))
                outcome(p, 384, y + 12, field(row, 4))
                outcome(p, 444, y + 12, field(row, 5))
            else
                let status = field(row, 3)
                let mut colour = role_ink
                if status == "clean" then colour = role_ink_dim
                else if status != "changed" then colour = role_accent end if
                label(p, 49, y + 12, brief(field(row, 1), 24), text_label, ink)
                label(p, 246, y + 12, brief(field(row, 2), 19), text_label, role_ink)
                label(p, 409, y + 12, status, text_label, colour)
            end if
        end if
        i = i + 1
    end while
    label(p, 36, 884, "Project   " + field(info, 3) + "  /  " + field(info, 4), text_label, role_ink)
    button(p, 332, 872, 74, "↑   Prev", true)
    button(p, 424, 872, 78, "↓   Next", true)
end fn

fn detail(p: Page, ui: Home)
    let d = record_at(ui, 2)
    let status = field(d, 4)
    p.canvas = line(p.canvas, depth_surface, role_line, 527, 264, 527, 914, true)
    label(p, 554, 265, "SELECTED PROJECT     /     " + field(d, 10), text_ambient, role_ink)
    label(p, 554, 296, brief(field(d, 0), 28), text_reading, role_display)
    label(p, 554, 354, brief(field(d, 1), 60), text_label, role_ink)
    if status == "empty" then return end if
    label(p, 554, 390, brief(field(d, 2), 24) + "    /    " + field(d, 3), text_label, role_ink)
    let mut state = status
    if field(d, 11) != "—" then state = field(d, 11) + "  " + status end if
    label(p, 840, 390, state, text_label, role_ink)
    label(p, 554, 423, field(d, 12), text_ambient, role_ink)
    rule(p, 554, 966, 455)
    label(p, 554, 487, "CHANGES    " + field(d, 8) + "  /  " + field(d, 9) + "       STAGED    " + field(d, 13), text_ambient, role_ink)
    if field(d, 9) == "0" then
        let mut hint = "No local changes."
        if status == "unavailable" then hint = "Scan incomplete. Check the checkout and refresh." end if
        if status == "pending" then hint = "Finish the pending operation before updating." end if
        if status == "detached" then hint = "Switch to a branch to enable actions." end if
        label(p, 554, 569, hint, text_label, role_ink)
    else
        button(p, 794, 473, 76, "←   Prev", true)
        button(p, 888, 473, 78, "→   Next", true)
    end if
    let mut i: i32 = 0
    while i < 5
        let row = record_at(ui, i + 11)
        if field(row, 0) != "-" then
            let mut ink = role_ink
            let y = 539 + 47 * i
            if field(row, 0) == "1" then
                ink = role_accent
                p.canvas = line(p.canvas, depth_surface, ink, 554, y + 6, 554, y + 30, false)
            end if
            label(p, 566, y + 4, field(row, 1), text_label, ink)
            label(p, 664, y + 4, brief(field(row, 2), 41), text_label, role_ink)
        end if
        i = i + 1
    end while
    rule(p, 554, 966, 790)
    let mut toggle = "Stage    S"
    if field(d, 5) == "unstage" then toggle = "Unstage   S" end if
    button(p, 554, 822, 107, toggle, field(d, 5) != "-")
    button(p, 700, 822, 120, "Check in    C", field(d, 6) == "1")
    button(p, 858, 822, 108, "Update   U", field(d, 7) == "1")
    let mut hint = "Check in staged changes locally. Update fast-forwards from origin."
    if field(d, 14) == "1" then hint = "Branches diverged at last fetch. Review before merging." end if
    if status == "changed" and field(d, 13) != "0" and field(d, 6) != "1" then
        hint = "Check-in unavailable. Review links, submodules or unreadable index entries."
    end if
    if status == "conflict" then hint = "Resolve conflicts in the checkout, then refresh." end if
    if status == "pending" then hint = "Complete the pending operation, then refresh." end if
    if status == "detached" then hint = "Switch to a branch to enable actions." end if
    if status == "unavailable" then hint = "Actions are disabled for incomplete scans." end if
    label(p, 554, 895, hint, text_ambient, role_ink)
end fn

fn checks_detail(p: Page, ui: Home)
    let d = record_at(ui, 2)
    p.canvas = line(p.canvas, depth_surface, role_line, 527, 264, 527, 914, true)
    let branch = brief(field(d, 2), 23) + "   /   " + field(d, 3)
    if field(d, 4) != "empty" then
        label(p, 554, 265, "LOCAL   /   " + field(d, 6) + "      " + branch, text_ambient, role_ink)
    end if
    label(p, 554, 296, brief(field(d, 0), 28), text_reading, role_display)
    label(p, 554, 354, brief(field(d, 1), 60), text_label, role_ink)
    if field(d, 4) == "empty" then return end if
    let mut ink = role_ink
    if field(d, 7) == "invalid" or field(d, 7) == "mismatch" then ink = role_accent end if
    label(p, 554, 391, brief(field(d, 5), 17) + "   /   " + field(d, 7), text_label, ink)
    label(p, 800, 391, "Tag   " + field(d, 8), text_label, role_ink)
    label(p, 554, 427, "Latest check", text_ambient, role_ink)
    outcome(p, 637, 422, field(d, 15))
    label(p, 800, 427, "Worktree   " + field(d, 4), text_ambient, role_ink)
    rule(p, 554, 966, 455)
    label(p, 554, 487, "LOCAL RUNS      " + field(d, 9) + "  /  " + field(d, 10), text_ambient, role_ink)
    if field(d, 10) == "0" then
        label(p, 554, 570, "No local runs recorded.", text_label, role_ink)
        label(p, 554, 607, "Choose an available action below to start.", text_label, role_ink_dim)
    else
        button(p, 794, 473, 76, "←   Prev", true)
        button(p, 888, 473, 78, "→   Next", true)
        label(p, 554, 540, "UTC", text_ambient, role_ink_dim)
        label(p, 641, 540, "ACTION", text_ambient, role_ink_dim)
        label(p, 701, 540, "RESULT", text_ambient, role_ink_dim)
        label(p, 774, 540, "SCOPE", text_ambient, role_ink_dim)
        label(p, 847, 540, "REVISION", text_ambient, role_ink_dim)
        label(p, 911, 540, "DETAIL", text_ambient, role_ink_dim)
        let mut i: i32 = 0
        while i < 5
            let row = record_at(ui, i + 11)
            if field(row, 0) != "-" then
                let y = 579 + 40 * i
                label(p, 554, y, field(row, 0), text_ambient, role_ink)
                label(p, 641, y, field(row, 1), text_ambient, role_ink)
                label(p, 701, y, field(row, 2), text_ambient, result_ink(field(row, 2)))
                label(p, 774, y, field(row, 3), text_ambient, role_ink)
                label(p, 847, y, field(row, 4), text_ambient, role_ink)
                label(p, 911, y, brief(field(row, 5), 9), text_ambient, role_ink)
            end if
            i = i + 1
        end while
    end if
    rule(p, 554, 966, 790)
    button(p, 554, 822, 88, "Check   K", field(d, 11) == "1")
    button(p, 655, 822, 89, "Build   B", field(d, 12) == "1")
    button(p, 760, 822, 78, "CI   I", field(d, 13) == "1")
    button(p, 852, 822, 114, "Scan index   A", field(d, 14) == "1")
    let mut hint = "Run totals count only results on the current, clean revision."
    if field(d, 11) != "1" then hint = "Check the project manifest and version to enable runs." end if
    if field(d, 6) == "cmake-unit" then hint = "Run project checks from the shared CMake parent." end if
    if field(d, 16) == "1" then hint = "!   A run with local edits failed or was incomplete. Review its scope above." end if
    if field(d, 14) != "1" then hint = "Review the checkout in Projects before running actions." end if
    label(p, 554, 895, hint, text_ambient, role_ink)
end fn

fn prompt(p: Page, ui: Home)
    let d = record_at(ui, 2)
    p.canvas = fill(p.canvas, depth_surface, role_field, 100, 330, 800, 340)
    p.canvas = corner_marks(p.canvas, depth_surface, role_accent, 100, 330, 800, 340, 22)
    let mut heading = "Find a project"
    let mut caption = "Search by path. Leave blank to clear the search."
    if ui.mode == "commit" then
        heading = "Check in staged changes    /    " + field(d, 13)
        caption = "Local commit on " + brief(field(d, 2), 32) + "   /   Enter a commit message."
    else if ui.mode == "sync" then
        heading = "Update from origin?"
        caption = "Fetch and fast-forward " + brief(field(d, 2), 40) + " if possible."
    else if ui.mode == "audit" then
        heading = "Scan the Git index?"
        caption = "Check all indexed files. Home records the count and status only."
    else if ui.mode != "search" then
        heading = "Run djinn " + ui.mode + "?"
        caption = "This can execute project code and write files. Continue only for a trusted checkout."
    end if
    label(p, 133, 361, heading, text_reading, role_display)
    label(p, 133, 429, caption, text_label, role_ink)
    if ui.mode == "search" then
        label(p, 133, 490, brief(ui.input, 82) + "▏", text_label, role_ink)
    else
        label(p, 133, 480, brief(field(d, 1), 92), text_label, role_ink)
        if ui.mode == "commit" then
            label(p, 133, 527, brief(ui.input, 82) + "▏", text_label, role_display)
        end if
    end if
    button(p, 133, 589, 130, "Cancel    Esc", true)
    button(p, 686, 589, 175, "Confirm    Enter", ui.mode != "commit" or trim(ui.input) != "")
end fn

# Project the Lambda scene onto the NIL Display output without a web server.
fn draw(f: i64, p: Page, i: i32) -> Result<i64, text>
    let s = p.canvas
    let x = s.x[i]
    let y = s.y[i]
    let ink = s.role[i]
    let op = s.kind[i]
    if op == draw_text then
        return dp_push_text(f, x, y, field(p.words, s.text[i]), s.size[i], ink)
    end if
    if op == draw_ring then return dp_push_ring(f, x, y, s.w[i], ink, s.dashed[i]) end if
    if op == draw_fill then return dp_push_fill(f, x, y, s.w[i], s.h[i], ink) end if
    if op == draw_line then return dp_push_line(f, x, y, s.w[i], s.h[i], ink, s.dashed[i]) end if
    if op == draw_corner_marks then return dp_push_corner_marks(f, x, y, s.w[i], s.h[i], ink, s.arm[i]) end if
    return Result.Error("Unknown Home primitive.")
end fn

pub fn paint(output: i64, ui: Home) -> text
    let mut palette = palette_light()
    if ui.dark then palette = palette_dark() end if
    let mut i: i32 = 0
    while i < role_count
        let c = resolve(palette, i)
        let ink = dp_set_role(output, i, c.r, c.g, c.b, c.a)
        if ink.is_error() then return ink.unwrap_error() end if
        i = i + 1
    end while
    let p = Page { canvas: new_scene(1280, 800), words: vec_new<text>() }
    let info = record_at(ui, 0)
    header(p, ui, info)
    projects(p, ui, info)
    if showing_checks(ui) then checks_detail(p, ui)
    else detail(p, ui) end if
    rule(p, 34, 966, 941)
    let mut footer = field(info, 5)
    if footer == " " then
        let mut target = "Change"
        if showing_checks(ui) then target = "Run history" end if
        footer = "Tab   Switch view       ↑ ↓   Project       ← →   " + target + "       /   Search       R   Refresh       T   Theme       Q   Quit"
    end if
    if ui.busy then footer = "Working…   Waiting for Djinn to refresh the report." end if
    label(p, 35, 957, footer, text_label, role_ink)
    if ui.mode != "" then prompt(p, ui) end if
    if not complete_scene(p.canvas) then return "Incomplete Home scene." end if
    let start = dp_begin_frame(output)
    if start.is_error() then return start.unwrap_error() end if
    let frame = start.unwrap()
    i = 0
    while i < primitive_count(p.canvas)
        let command = draw(frame, p, i)
        if command.is_error() then return command.unwrap_error() end if
        i = i + 1
    end while
    let submitted = dp_submit_frame(frame)
    if submitted.is_error() then return submitted.unwrap_error() end if
    return ""
end fn

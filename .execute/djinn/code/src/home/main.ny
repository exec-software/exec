# Copyright (C) MMVIII - MMXXVI Execute Software. All rights reserved.
module home.main

import nil.std.core
import nil.std.system
import nil.std.collections
import nil.std.io
import nil.std.datetime
import nil.std.text
import home.page
import nildisplay

fn receive(ui: Home, folder: text) -> text
    let path = folder + "/view"
    let response = read_text(path)
    if response.is_error() then return "Could not read the workspace report." end if
    let rows = split(response.unwrap(), "\n")
    if vec_length(rows) != 16 then return "Invalid workspace report." end if
    if delete(path).is_error() then return "Could not consume the workspace report." end if
    ui.rows = rows
    ui.busy = false
    return ""
end fn

fn begin_action(ui: Home, action: text) -> text
    let d = record_at(ui, 2)
    if (action == "package" or action == "check") and field(d, 11) != "1" then return "" end if
    if action == "build" and field(d, 12) != "1" then return "" end if
    if action == "ci" and field(d, 13) != "1" then return "" end if
    if action == "audit" and field(d, 14) != "1" then return "" end if
    if action == "sync" and field(d, 7) != "1" then return "" end if
    if action == "commit" and field(d, 6) != "1" then return "" end if
    if action == "toggle" then
        if field(d, 5) == "-" then return "" end if
        return field(d, 5)
    end if
    ui.mode = action
    ui.input = ""
    return ""
end fn

fn finish(ui: Home, confirm: bool) -> text
    if confirm and ui.mode == "commit" and trim(ui.input) == "" then return "" end if
    let mut command = ""
    if confirm then command = ui.mode + "\t" + ui.input end if
    ui.input = ""
    ui.mode = ""
    return command
end fn

fn keypress(ui: Home, key: i64, modifiers: i64) -> text
    if ui.busy then return "" end if
    if ui.mode != "" then
        if key == 27 then return finish(ui, false) end if
        if key == 13 then return finish(ui, true) end if
        if ui.mode != "search" and ui.mode != "commit" then return "" end if
        if key == 8 and ui.input.len() > 0 then
            ui.input = ui.input.substr(0, ui.input.len() - 1)
        end if
        if key >= 32 and key <= 126 and ui.input.len() < 120 and modifiers % 4096 < 4 then
            let mut ch = from_byte(key)
            if modifiers % 4 != 0 then
                let keys = "`1234567890-=[]\\;',./"
                let shifted = "~!@#$%^&*()_+{}|:\"<>?"
                let position = index_of(keys, ch)
                if position >= 0 then ch = char_at(shifted, position)
                else ch = to_upper(ch) end if
            end if
            ui.input = ui.input + ch
        end if
        return ""
    end if
    if modifiers % 4096 >= 4 then return "" end if
    if key == 9 and modifiers % 4 != 0 then return "panel\t-" end if
    if key == 9 then return "panel" end if
    if showing_packages(ui) then
        if key == 112 then return begin_action(ui, "package") end if
        if key == 50 then return "filter\tmissing" end if
    else if showing_checks(ui) then
        if key == ND_KEY_LEFT then return "history\t-" end if
        if key == ND_KEY_RIGHT then return "history\t+" end if
        if key == 50 then return "filter\tfailed" end if
        if key == 107 then return begin_action(ui, "check") end if
        if key == 98 then return begin_action(ui, "build") end if
        if key == 105 then return begin_action(ui, "ci") end if
        if key == 97 then return begin_action(ui, "audit") end if
    else
        if key == ND_KEY_LEFT then return "file\t-" end if
        if key == ND_KEY_RIGHT then return "file\t+" end if
        if key == 99 then return begin_action(ui, "commit") end if
        if key == 117 then return begin_action(ui, "sync") end if
        if key == 115 then return begin_action(ui, "toggle") end if
    end if
    if key == ND_KEY_UP then return "project\t-" end if
    if key == ND_KEY_DOWN then return "project\t+" end if
    if key == 49 then return "filter\tall" end if
    if key == 50 then return "filter\tchanged" end if
    if key == 51 then return "filter\tattention" end if
    if key == 47 then return begin_action(ui, "search") end if
    if key == 27 then return "search\t" end if
    if key == 114 then return "refresh" end if
    if key == 113 then return "quit" end if
    if key == 116 then ui.dark = not ui.dark end if
    return ""
end fn

fn press(ui: Home, x: i32, y: i32) -> text
    if ui.busy then return "" end if
    if ui.mode != "" then
        if y >= 589 and y <= 635 then
            if x >= 133 and x <= 263 then return finish(ui, false) end if
            if x >= 686 and x <= 861 then return finish(ui, true) end if
        end if
        return ""
    end if
    if y >= 42 and y <= 88 then
        if x >= 252 and x <= 340 then return "panel\tprojects" end if
        if x >= 352 and x <= 430 then return "panel\tchecks" end if
        if x >= 441 and x <= 535 then return "panel\tpackages" end if
        if x >= 766 and x <= 858 then return "refresh" end if
        if x >= 878 and x <= 966 then ui.dark = not ui.dark end if
    end if
    if x >= 34 and x <= 502 then
        if y >= 261 and y <= 307 then
            if x < 85 then return "filter\tall" end if
            if x < 170 and showing_packages(ui) then return "filter\tmissing" end if
            if x < 170 and showing_checks(ui) then return "filter\tfailed" end if
            if x < 170 then return "filter\tchanged" end if
            if x < 278 then return "filter\tattention" end if
            if x >= 317 then return begin_action(ui, "search") end if
        end if
        if y >= 374 and y < 862 then return "project\t" + Convert.i32_to_text((y - 374) / 61) end if
        if y >= 872 and y <= 918 then
            if x >= 332 and x <= 406 then return "project\t-" end if
            if x >= 424 then return "project\t+" end if
        end if
    end if
    if x >= 554 and x <= 966 then
        if showing_packages(ui) then
            if y >= 822 and y <= 868 then
                if x <= 714 then return begin_action(ui, "package") end if
                if x >= 824 and field(record_at(ui, 2), 4) != "empty" then return "panel\tchecks" end if
            end if
            return ""
        end if
        if showing_checks(ui) then
            if y >= 473 and y <= 519 then
                if x >= 794 and x <= 870 then return "history\t-" end if
                if x >= 888 then return "history\t+" end if
            end if
            if y >= 822 and y <= 868 then
                if x <= 642 then return begin_action(ui, "check") end if
                if x >= 655 and x <= 744 then return begin_action(ui, "build") end if
                if x >= 760 and x <= 838 then return begin_action(ui, "ci") end if
                if x >= 852 then return begin_action(ui, "audit") end if
            end if
            return ""
        end if
        if y >= 473 and y <= 519 then
            if x >= 794 and x <= 870 then return "file\t-" end if
            if x >= 888 then return "file\t+" end if
        end if
        if y >= 539 and y < 774 then return "file\t" + Convert.i32_to_text((y - 539) / 47) end if
        if y >= 822 and y <= 868 then
            if x <= 661 then return begin_action(ui, "toggle") end if
            if x >= 700 and x <= 820 then return begin_action(ui, "commit") end if
            if x >= 858 then return begin_action(ui, "sync") end if
        end if
    end if
    return ""
end fn

fn interact(session: i64, output: i64, folder: text, once: bool) -> text
    let ui = Home { rows: vec_new<text>(), mode: "", input: "", busy: false, dark: false }
    let loaded = receive(ui, folder)
    if loaded != "" then return loaded end if
    let mut redraw = true
    let mut suspended = false
    let mut pending_since: i64 = 0
    loop
        if ui.busy and exists(folder + "/view") then
            let updated = receive(ui, folder)
            if updated != "" then return updated end if
            redraw = true
        end if
        # Short moves paint only the new selection. Show progress for a
        # slower request and back off while the controller finishes it.
        let mut wait_ms: i64 = 250
        if ui.busy then
            wait_ms = 40
            if pending_since != 0 then
                if monotonic_milliseconds() - pending_since < 80 then
                    wait_ms = 5
                else
                    pending_since = 0
                    redraw = true
                end if
            end if
        end if
        if redraw and not suspended then
            let failure = paint(output, ui)
            if failure != "" or once then return failure end if
            redraw = false
        end if
        let waited = dp_wait(session, wait_ms)
        if waited.is_error() then return waited.unwrap_error() end if
        let event = waited.unwrap()
        if event != 0 then
            let kind = dp_event_field(event, "kind").unwrap_or(-1)
            let mut command = ""
            if kind == ND_KEY_PRESSED then
                let key = dp_event_field(event, "keycode").unwrap_or(-1)
                let mods = dp_event_field(event, "modifiers").unwrap_or(-1)
                command = keypress(ui, key, mods)
                redraw = true
            else if kind == ND_POINTER_PRESSED then
                if dp_event_field(event, "button").unwrap_or(0) == ND_BUTTON_LEFT then
                    let x = dp_event_field(event, "x_thousandths").unwrap_or(-1)
                    let y = dp_event_field(event, "y_thousandths").unwrap_or(-1)
                    command = press(ui, x as i32, y as i32)
                    redraw = true
                end if
            else if kind == ND_OUTPUT_CHANGED or kind == ND_SESSION_RESUMED then
                suspended = false
                redraw = true
            else if kind == ND_SESSION_SUSPENDED then suspended = true
            else if kind == ND_CLOSE_REQUESTED then command = "quit" end if
            if dp_release_event(event).is_error() or kind < 0 then return "Display event failed." end if
            if command == "quit" then return "" end if
            if command != "" then
                let sent = write_bytes_atomic(folder + "/request", to_bytes(command), false)
                if sent.is_error() then return "Could not send the selected action." end if
                writeln("djinn.home.request")
                flush()
                ui.busy = true
                pending_since = monotonic_milliseconds()
                redraw = false
            end if
        end if
    end loop
    return ""
end fn

fn main() -> i32
    if arg_count() == 1 and arg(0) == "--protocol" then
        writeln("djinn.home.display.v4")
        return 0
    end if
    if arg_count() < 2 then
        write_error("Launch this window with djinn home.\n")
        return 1
    end if
    let opened = dp_open_session(arg(0))
    if opened.is_error() then
        write_error("Djinn Home: " + opened.unwrap_error() + "\n")
        return 1
    end if
    let session = opened.unwrap()
    let screen = dp_output_at(session, 0)
    let mut failure = "No display output."
    if screen.is_ok() then
        failure = interact(session, screen.unwrap(), arg(1), arg_count() > 2 and arg(2) == "--once")
    end if
    let closed = dp_close_session(session)
    if failure != "" then
        write_error("Djinn Home: " + failure + "\n")
        return 1
    end if
    if closed.is_error() then return 1 end if
    return 0
end fn

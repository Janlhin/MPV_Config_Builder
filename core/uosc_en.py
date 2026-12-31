# -*- coding: utf-8 -*-
"""uosc 选项说明的英文版（`core/uosc.py` 的 OPTIONS / GROUPS 是中文原表，这里只补英文）。

与中文表逐键对应，`tests/test_uosc_en.py` 守着「每个键都有英文、英文里没有中文」。
内容同样取自 uosc 官方默认 `uosc.conf` 的注释，不另编。
"""

GROUPS_EN = {
    "timeline": ("Timeline", "The timeline above the progress bar: style, size, cache bar and chapter heatmap"),
    "progress": ("Progress bar", "The thin progress bar shown when the timeline is hidden"),
    "controls": ("Controls", "Which buttons the control bar has, its size and spacing"),
    "volume": ("Volume & speed", "Volume slider and speed control"),
    "menu": ("Menus", "Size and search of the context and track menus"),
    "topbar": ("Top bar & window", "Title bar at the top and the window border"),
    "look": ("Look", "Overall scale, fonts, corner radius, colours and animation"),
    "files": ("Files & folders", "Which extensions count as what, start folder, how files are deleted"),
    "misc": ("Chapters, language, subtitles", "Chapter ranges, interface language, subtitle download folder"),
}

OPTIONS_EN = {
    "timeline_style": "Timeline style: line (thin) / bar (thick)",
    "timeline_line_width": "Width of the timeline line in line style (px)",
    "timeline_size": "Height of the fully expanded timeline (px); 0 hides it",
    "timeline_persistency": "Keep the timeline visible in these states, comma-separated: "
                            "paused / audio / image / video / idle / windowed / fullscreen",
    "timeline_border": "Width of the separator line above the timeline (px)",
    "timeline_step": "Seconds to seek per wheel step on the timeline; add `!` for exact seeks (e.g. 5!)",
    "timeline_cache": "Show the stream's buffered range on the timeline",
    "timeline_heatmap": "YouTube heatmap: overlay on the timeline / above it / no",
    "timeline_mbtn_right": "Command to run on right click on the timeline; `{time}` is replaced by the seconds",
    "progress": "When to show the thin progress bar: windowed / fullscreen / always / never",
    "progress_size": "Height of the thin progress bar (px)",
    "progress_line_width": "Line width of the thin progress bar (px)",
    "controls": "Buttons on the control bar, in order (comma-separated spec; supports shorthands, "
                "command:, toggle:, cycle: and more)",
    "controls_size": "Size of the control bar buttons (px)",
    "controls_margin": "Space between the control bar and the timeline (px)",
    "controls_spacing": "Space between control bar buttons (px)",
    "controls_persistency": "Keep the controls visible in these states; same values as timeline_persistency",
    "volume": "Which side the volume slider is on: right / left / none",
    "volume_size": "Height of the volume slider (px)",
    "volume_border": "Width of the volume slider's separator line (px)",
    "volume_step": "Volume change per wheel step on the slider",
    "volume_persistency": "Keep the volume slider visible in these states; same values as timeline_persistency",
    "speed_step": "Speed change per wheel step on the speed control",
    "speed_step_is_factor": "Change speed by multiplying (yes) or by adding (no)",
    "speed_persistency": "Keep the speed control visible in these states; same values as timeline_persistency",
    "menu_item_height": "Height of each menu row (px)",
    "menu_min_width": "Minimum menu width (px)",
    "menu_padding": "Padding inside menus (px)",
    "menu_type_to_search": "Typing in an open menu starts a search (yes); when off, press / or Ctrl+F first",
    "top_bar": "Title bar at the top: always / no-border (only when borderless) / never",
    "top_bar_size": "Height of the top bar (px)",
    "top_bar_controls": "Which side the window buttons are on: right / left / no",
    "top_bar_title": "Top bar title: yes (mpv's media title) / no / or a custom template",
    "top_bar_alt_title": "Alternative title template, e.g. `${filename}`; hidden when equal to the main title",
    "top_bar_alt_title_place": "Where the alternative title goes: below the main title / toggle by clicking the bar",
    "top_bar_flash_on": "Flash the top bar when loading these: audio / video / image / chapter",
    "top_bar_persistency": "Keep the top bar visible in these states; same values as timeline_persistency",
    "window_border_size": "Width of the window border uosc draws in borderless mode",
    "scale": "Overall interface scale (1 = original size)",
    "scale_fullscreen": "Interface scale in fullscreen",
    "font_scale": "Text scale (follows mpv's osd-font)",
    "text_border": "Outline width of text and icons drawn directly over the video",
    "border_radius": "Corner radius of buttons, menus and other boxes (px)",
    "color": "Colour overrides, comma-separated `name=rgbhex`, e.g. `foreground=f0f0f0,background=101010`",
    "opacity": "Opacity overrides, comma-separated `name=0-1`, e.g. `timeline=0.9,menu=0.95`",
    "refine": "Trade a little performance for finer results: text_width (measure each glyph) / "
              "sorting (language-aware sorting, Windows only)",
    "animation_duration": "Animation length (ms)",
    "flash_duration": "How long flash-* commands show elements (ms)",
    "proximity_in": "Elements are fully shown when the cursor is closer than this (px)",
    "proximity_out": "Elements are fully hidden when the cursor is farther than this (px)",
    "font_bold": "Use bold text everywhere",
    "destination_time": "What the timeline's end time shows: total / playtime-remaining (at current speed) / "
                        "time-remaining",
    "time_precision": "Decimal places in timestamps (0 = none)",
    "buffered_time_threshold": "Show the buffered time on the timeline when below this many seconds; 0 = never",
    "autohide": "Hide the interface together with mpv's cursor-autohide",
    "pause_indicator": "Pause indicator: flash / static / manual (controlled by a command)",
    "stream_quality_options": "Resolutions listed in the stream quality menu",
    "video_types": "Extensions treated as video (comma-separated)",
    "audio_types": "Extensions treated as audio (comma-separated)",
    "image_types": "Extensions treated as images (comma-separated)",
    "subtitle_types": "Extensions listed when loading subtitles (comma-separated)",
    "playlist_types": "Extensions treated as playlists (comma-separated)",
    "load_types": "File types to look for when autoloading the next file: video / audio / image / playlist / same",
    "default_directory": "Start folder of the open-file menu; `{drives}` = the list of Windows drives",
    "show_hidden_files": "Show files starting with a dot in folder listings",
    "use_trash": "Move deleted files to the recycle bin (needs a trash tool on the system)",
    "adjust_osd_margins": "Adjust mpv's subtitle / OSD margins as interface elements show and hide",
    "autoload": "Without a playlist, play the next file in the same folder when the current one ends",
    "shuffle": "uosc's own shuffle for the next file (doesn't change the real playlist)",
    "chapter_ranges": "Chapter range markers, `type:colour`, comma-separated (openings / endings / intros / "
                      "outros / ads)",
    "chapter_range_patterns": "Extra patterns to detect simple chapter ranges: `type:pattern`",
    "languages": "Interface language priority list; `slang` follows mpv's slang setting",
    "subtitles_directory": "Where online subtitles are downloaded; prefix `!` to store all subtitles there",
    "disable_elements": "Interface elements to turn off entirely, comma-separated: window_border / top_bar / "
                        "timeline / controls / volume / idle_indicator / audio_indicator / "
                        "buffering_indicator / pause_indicator",
}


def _plain(name):
    """去掉中文分组名前面的 emoji（新界面不用 emoji）：「⏱️ 时间轴」→「时间轴」。"""
    head, _, rest = str(name).partition(" ")
    return rest if rest and not any("\u4e00" <= ch <= "\u9fff" for ch in head) else str(name)


def localize(data):
    """给 uosc.load() 的结果补上界面要用的文案（原地改，返回同一个 dict）。

    每行加 `desc`、每组加 `label`：中文就是原表（去掉 emoji），英文取本表。
    `zh` 字段原样保留，旧页面还在用。
    """
    from .i18n import get_lang
    # de → en → zh：德语没有单独 uosc 词典时回退英文，绝不漏中文（#58）
    en = get_lang() in ("en", "de")
    for g in data.get("groups") or []:
        if g["id"] == "unknown":
            g["label"] = "Keys not in this tool's list" if en else _plain(g["name"])
            if en:
                g["desc"] = "Keys from newer uosc versions this tool doesn't know; kept as they are"
            continue
        g["label"] = GROUPS_EN.get(g["id"], (g["name"],))[0] if en else _plain(g["name"])
        if en and g["id"] in GROUPS_EN:
            g["desc"] = GROUPS_EN[g["id"]][1]
    for r in data.get("rows") or []:
        if r.get("kind") == "kv":
            r["desc"] = OPTIONS_EN.get(r.get("key"), r.get("zh") or "") if en else (r.get("zh") or "")
    if en and not data.get("exists", True):
        data["detail"] = "The target folder has no script-opts/uosc.conf."
        data["hint"] = ("Only bundles that include uosc have this file. Create a default one here, "
                        "or make it yourself at: " + str(data.get("path") or ""))
    return data
